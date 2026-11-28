"""TCP vs. UDP benchmark client.

Runs a repeatable grid of experiments (payload size x simulated loss rate) for
both protocols against server.py, then prints summary tables and saves the
results to results/benchmark_results.csv and .json.

How the network impairments are emulated (works on localhost):
  * Delay   - every message carries a delay value; the server holds its ack
              for 2 x delay, so each round trip gets 2 x delay ms added.
  * Loss    - each message is "lost" on the forward path with probability p.
      UDP: the datagram is simply never delivered. Nothing recovers it.
      TCP: the sender behaves like real TCP: it stalls for one recovery period
           (fast retransmit ~ 1 RTT), retransmits, and halves its congestion
           window (AIMD). Delivery stays 100 %, throughput and latency suffer.
  * Rate    - UDP has no congestion control, so it is sent at a fixed paced
              rate (--udp-rate packets/s). TCP's rate is set by its window.

Usage:
    python client.py --host 127.0.0.1 --delay 5 --packets 2000
"""

import argparse
import csv
import json
import os
import random
import socket
import statistics
import threading
import time

from protocol import (ACK, HEADER, KIND_ACK, KIND_DATA, KIND_END, KIND_STATS,
                      build_message, recv_exact)

BUFFER_SIZE = 4 * 1024 * 1024


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def compute_metrics(proto, payload, loss_cfg, delay_ms, sent, rtts, first_send,
                    last_ack, server_rx, retransmissions):
    """Turn raw per-packet RTT samples into the summary metrics."""
    delivered = len(rtts)
    rtt_list = [rtts[s] * 1000 for s in sorted(rtts)]          # ms, in seq order
    duration = max(last_ack - first_send, 1e-9) if delivered else 0.0
    delivered_bytes = delivered * payload

    # Jitter = mean absolute difference between consecutive RTT samples (RFC 3550 idea)
    diffs = [abs(b - a) for a, b in zip(rtt_list, rtt_list[1:])]

    return {
        "protocol": proto,
        "payload_bytes": payload,
        "sim_loss_pct": loss_cfg,
        "delay_ms": delay_ms,
        "packets_sent": sent,
        "packets_delivered": delivered,
        "server_received": server_rx if server_rx is not None else "",
        "retransmissions": retransmissions,
        "transfer_time_s": round(duration, 4),
        "throughput_mbps": round(delivered_bytes * 8 / duration / 1e6, 3) if duration else 0.0,
        "throughput_kBps": round(delivered_bytes / 1024 / duration, 2) if duration else 0.0,
        "avg_rtt_ms": round(statistics.mean(rtt_list), 3) if rtt_list else 0.0,
        "min_rtt_ms": round(min(rtt_list), 3) if rtt_list else 0.0,
        "max_rtt_ms": round(max(rtt_list), 3) if rtt_list else 0.0,
        "jitter_ms": round(statistics.mean(diffs), 3) if diffs else 0.0,
        "packet_loss_pct": round(100 * (sent - delivered) / sent, 2),
    }


# --------------------------------------------------------------------------- #
# TCP test: real kernel TCP + emulated loss recovery and AIMD congestion window
# --------------------------------------------------------------------------- #
def run_tcp_test(args, test_id, payload, loss_pct, rng):
    sock = socket.create_connection((args.host, args.tcp_port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    base_rtt = 2 * args.delay / 1000
    recovery = max(base_rtt, args.min_rto / 1000)   # time to detect + repair a loss
    rtts, server_rx = {}, [None]
    state = {"acked": 0, "cwnd": 10.0, "ssthresh": float(args.max_window),
             "last_ack": 0.0}
    cond = threading.Condition()

    def receiver():
        while True:
            data = recv_exact(sock, ACK.size)
            if data is None:
                return
            kind, _, seq, ts, rx_pkts, _ = ACK.unpack(data)
            now = time.perf_counter()
            if kind == KIND_STATS:
                server_rx[0] = rx_pkts
                return
            with cond:
                rtts[seq] = now - ts
                state["acked"] += 1
                state["last_ack"] = now
                if state["cwnd"] < state["ssthresh"]:
                    state["cwnd"] += 1                       # slow start
                else:
                    state["cwnd"] += 1 / state["cwnd"]       # congestion avoidance
                state["cwnd"] = min(state["cwnd"], args.max_window)
                cond.notify()

    rx_thread = threading.Thread(target=receiver, daemon=True)
    rx_thread.start()

    retransmissions, last_cut = 0, 0.0
    first_send = time.perf_counter()
    for seq in range(args.packets):
        with cond:                                           # respect congestion window
            while seq - state["acked"] >= int(state["cwnd"]):
                cond.wait()
        ts = time.perf_counter()                             # first transmission attempt
        if rng.random() < loss_pct / 100:
            retransmissions += 1
            with cond:                                       # multiplicative decrease,
                if ts - last_cut > base_rtt:                 # at most once per RTT
                    state["ssthresh"] = max(state["cwnd"] / 2, 2)
                    state["cwnd"] = state["ssthresh"]
                    last_cut = ts
            time.sleep(recovery)                             # head-of-line stall
        sock.sendall(build_message(KIND_DATA, test_id, seq, ts, args.delay, payload))

    with cond:
        while state["acked"] < args.packets:
            cond.wait()
    sock.sendall(build_message(KIND_END, test_id, 0, time.perf_counter(), args.delay, HEADER.size))
    rx_thread.join(timeout=2 + base_rtt)
    sock.close()

    return compute_metrics("TCP", payload, loss_pct, args.delay, args.packets, rtts,
                           first_send, state["last_ack"], server_rx[0], retransmissions)


# --------------------------------------------------------------------------- #
# UDP test: paced datagrams, emulated drops, no recovery
# --------------------------------------------------------------------------- #
def run_udp_test(args, test_id, payload, loss_pct, rng):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, BUFFER_SIZE)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, BUFFER_SIZE)
    sock.settimeout(0.05)
    server = (args.host, args.udp_port)

    rtts, server_rx = {}, [None]
    state = {"last_ack": 0.0, "done_sending": None}

    def receiver():
        while True:
            try:
                data, _ = sock.recvfrom(1024)
            except socket.timeout:
                done = state["done_sending"]
                if done and time.perf_counter() - done > 2 * args.delay / 1000 + 0.3:
                    return                                   # nothing more will arrive
                continue
            now = time.perf_counter()
            kind, _, seq, ts, rx_pkts, _ = ACK.unpack(data)
            if kind == KIND_ACK:
                rtts[seq] = now - ts
                state["last_ack"] = now
            elif kind == KIND_STATS and server_rx[0] is None:
                server_rx[0] = rx_pkts

    rx_thread = threading.Thread(target=receiver, daemon=True)
    rx_thread.start()

    interval = 1 / args.udp_rate
    first_send = time.perf_counter()
    for seq in range(args.packets):
        target = first_send + seq * interval                 # constant pacing
        while (now := time.perf_counter()) < target:
            time.sleep(min(target - now, 0.001))
        if rng.random() < loss_pct / 100:
            continue                                         # dropped by the "network"
        sock.sendto(build_message(KIND_DATA, test_id, seq, now, args.delay, payload), server)

    time.sleep(2 * args.delay / 1000 + 0.05)
    for i in range(3):                                       # END is best effort
        sock.sendto(build_message(KIND_END, test_id, i, time.perf_counter(),
                                  args.delay, HEADER.size), server)
    state["done_sending"] = time.perf_counter()
    rx_thread.join()
    sock.close()

    return compute_metrics("UDP", payload, loss_pct, args.delay, args.packets, rtts,
                           first_send, state["last_ack"], server_rx[0], 0)


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #
COLUMNS = [("Proto", "protocol", 5), ("Payload", "payload_bytes", 7),
           ("SimLoss%", "sim_loss_pct", 8), ("Mbps", "throughput_mbps", 8),
           ("KB/s", "throughput_kBps", 9), ("RTT ms", "avg_rtt_ms", 8),
           ("Jitter ms", "jitter_ms", 9), ("Loss%", "packet_loss_pct", 6),
           ("Retx", "retransmissions", 5), ("Time s", "transfer_time_s", 7)]


def print_table(rows, title):
    print(f"\n{title}")
    header = " | ".join(f"{name:>{w}}" for name, _, w in COLUMNS)
    print(header)
    print("-" * len(header))
    for r in rows:
        print(" | ".join(f"{r[key]:>{w}}" for _, key, w in COLUMNS))


def save_results(rows, out_dir, meta):
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "benchmark_results.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    json_path = os.path.join(out_dir, "benchmark_results.json")
    with open(json_path, "w") as f:
        json.dump({"config": meta, "results": rows}, f, indent=2)
    print(f"\nSaved {csv_path} and {json_path}")


def main():
    p = argparse.ArgumentParser(description="TCP vs UDP benchmark client")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--tcp-port", type=int, default=5001)
    p.add_argument("--udp-port", type=int, default=5002)
    p.add_argument("--payloads", type=int, nargs="+", default=[64, 512, 1400, 4096])
    p.add_argument("--loss", type=float, nargs="+", default=[0, 2, 5, 10],
                   help="simulated forward-path loss rates in percent")
    p.add_argument("--delay", type=int, default=5, help="added one-way delay in ms")
    p.add_argument("--packets", type=int, default=2000, help="messages per test")
    p.add_argument("--udp-rate", type=float, default=4000, help="UDP send rate, packets/s")
    p.add_argument("--max-window", type=int, default=64, help="TCP max congestion window (packets)")
    p.add_argument("--min-rto", type=float, default=20, help="minimum TCP loss-recovery time in ms")
    p.add_argument("--seed", type=int, default=42, help="random seed for repeatable loss patterns")
    p.add_argument("--out", default="results")
    args = p.parse_args()

    rows, test_id = [], 1
    total = len(args.payloads) * len(args.loss) * 2
    print(f"Running {total} tests ({args.packets} messages each, "
          f"+{args.delay} ms one-way delay) against {args.host}")
    for payload in args.payloads:
        for loss in args.loss:
            for proto, runner in (("TCP", run_tcp_test), ("UDP", run_udp_test)):
                rng = random.Random(f"{args.seed}-{payload}-{loss}")  # same pattern for both
                result = runner(args, test_id, payload, loss, rng)
                rows.append(result)
                print(f"  [{test_id:2}/{total}] {proto} payload={payload:>4}B "
                      f"loss={loss:>4}% -> {result['throughput_mbps']:8.2f} Mbps, "
                      f"RTT {result['avg_rtt_ms']:7.2f} ms, lost {result['packet_loss_pct']}%",
                      flush=True)
                test_id += 1
                time.sleep(0.2)

    for payload in args.payloads:
        print_table([r for r in rows if r["payload_bytes"] == payload],
                    f"=== Payload {payload} bytes ===")
    save_results(rows, args.out, vars(args))


if __name__ == "__main__":
    main()
