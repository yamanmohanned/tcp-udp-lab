"""Deterministic, in-process model of the TCP/UDP lab.

This module re-implements, as a pure-Python discrete-event simulation, exactly
the behaviour that ``client.py`` + ``server.py`` produce over real sockets:

* the same per-condition random seed, so the *same packets are lost* as in the
  real benchmark;
* UDP: fixed pacing, a lost datagram is never recovered;
* TCP: a congestion window (slow start + congestion avoidance), loss =>
  head-of-line stall of one recovery period, retransmit, window halved at most
  once per RTT (AIMD);
* the same metric definitions (throughput, RTT, jitter, packet loss).

On top of that it adds an optional **bottleneck link** (finite bandwidth and a
drop-tail buffer) so users can watch congestion happen, and it records every
packet's timeline so the app can animate and plot it.

Running it needs no sockets, so it works on any host (including Streamlit
Community Cloud) and is fully repeatable.
"""

from __future__ import annotations

import heapq
import random
import statistics
from dataclasses import asdict, dataclass, field

PROTOCOLS = ("TCP", "UDP")
SEND_COST_S = 20e-6        # time the sending loop spends per packet (back-to-back sends)


# --------------------------------------------------------------------------- #
# Configuration and results
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SimConfig:
    payload: int = 1400            # message size in bytes
    loss_pct: float = 2.0          # random forward-path loss, percent
    delay_ms: float = 5.0          # one-way propagation delay, ms
    packets: int = 2000            # messages per test
    udp_rate: float = 4000.0       # UDP pacing, packets per second
    max_window: int = 64           # TCP max congestion window (packets)
    min_rto_ms: float = 20.0       # minimum TCP loss-recovery time, ms
    seed: int = 42                 # same seed => same loss pattern
    bandwidth_mbps: float = 0.0    # bottleneck rate; 0 = unlimited (loopback)
    buffer_pkts: int = 50          # bottleneck drop-tail queue, packets
    stack_overhead_ms: float = 0.5  # fixed OS/stack cost per round trip
    jitter_ms: float = 0.3         # random 0..jitter extra delay per packet
    # Calibration: the real lab measured ~5.5 ms more TCP RTT than UDP on the same
    # path (ACK scheduling / timer granularity in the test host). 0 = ideal TCP.
    tcp_extra_rtt_ms: float = 5.5

    def with_(self, **kw) -> "SimConfig":
        data = asdict(self)
        data.update(kw)
        return SimConfig(**data)


@dataclass
class Run:
    """Everything one simulated test produced."""

    proto: str
    cfg: SimConfig
    metrics: dict
    packets: list = field(default_factory=list)      # per-packet timelines
    cwnd_trace: list = field(default_factory=list)   # (t, cwnd, ssthresh)
    stalls: list = field(default_factory=list)       # (t_start, t_end)


# --------------------------------------------------------------------------- #
# Building blocks
# --------------------------------------------------------------------------- #
class _Bottleneck:
    """FIFO link with a finite rate and a drop-tail buffer."""

    def __init__(self, cfg: SimConfig):
        self.unlimited = cfg.bandwidth_mbps <= 0
        self.ser = 0.0 if self.unlimited else cfg.payload * 8 / (cfg.bandwidth_mbps * 1e6)
        self.buffer = cfg.buffer_pkts
        self.free_at = 0.0

    def offer(self, t: float):
        """Return the time the packet leaves the link, or None if tail-dropped."""
        if self.unlimited:
            return t
        backlog = max(self.free_at - t, 0.0) / self.ser     # packets ahead of us
        if backlog >= self.buffer:
            return None
        self.free_at = max(t, self.free_at) + self.ser
        return self.free_at


def _loss_rng(cfg: SimConfig) -> random.Random:
    # Identical to client.py, so the simulated loss pattern equals the real one.
    # (`:g` prints 2.0 as "2", which is how client.py's default --loss grid is seeded)
    return random.Random(f"{cfg.seed}-{cfg.payload}-{cfg.loss_pct:g}")


def _noise_rng(cfg: SimConfig, proto: str) -> random.Random:
    return random.Random(f"noise-{proto}-{cfg.seed}-{cfg.payload}-{cfg.loss_pct:g}")


def _metrics(proto, cfg, rtts, last_ack, retx, lost_random, lost_queue):
    rtt_list = [rtts[s] * 1000 for s in sorted(rtts)]            # ms, seq order
    delivered = len(rtt_list)
    duration = max(last_ack, 1e-9) if delivered else 0.0
    diffs = [abs(b - a) for a, b in zip(rtt_list, rtt_list[1:])]
    delivered_bytes = delivered * cfg.payload
    return {
        "protocol": proto,
        "payload_bytes": cfg.payload,
        "sim_loss_pct": cfg.loss_pct,
        "delay_ms": cfg.delay_ms,
        "bandwidth_mbps": cfg.bandwidth_mbps,
        "packets_sent": cfg.packets,
        "packets_delivered": delivered,
        "retransmissions": retx,
        "lost_random": lost_random,
        "lost_queue": lost_queue,
        "transfer_time_s": round(duration, 4),
        "throughput_mbps": round(delivered_bytes * 8 / duration / 1e6, 3) if duration else 0.0,
        "throughput_kBps": round(delivered_bytes / 1024 / duration, 2) if duration else 0.0,
        "avg_rtt_ms": round(statistics.mean(rtt_list), 3) if rtt_list else 0.0,
        "min_rtt_ms": round(min(rtt_list), 3) if rtt_list else 0.0,
        "max_rtt_ms": round(max(rtt_list), 3) if rtt_list else 0.0,
        "jitter_ms": round(statistics.mean(diffs), 3) if diffs else 0.0,
        "packet_loss_pct": round(100 * (cfg.packets - delivered) / cfg.packets, 2),
    }


# --------------------------------------------------------------------------- #
# UDP
# --------------------------------------------------------------------------- #
def simulate_udp(cfg: SimConfig, detail: bool = True) -> Run:
    rng, noise = _loss_rng(cfg), _noise_rng(cfg, "UDP")
    d = cfg.delay_ms / 1000
    stack = cfg.stack_overhead_ms / 1000
    jit = cfg.jitter_ms / 1000
    p = cfg.loss_pct / 100
    link = _Bottleneck(cfg)
    interval = 1 / cfg.udp_rate

    rtts, packets = {}, []
    last_ack = 0.0
    lost_random = lost_queue = 0
    for seq in range(cfg.packets):
        send_t = seq * interval                      # constant pacing
        cause, out = None, None
        if rng.random() < p:
            cause = "random"
        else:
            out = link.offer(send_t)
            if out is None:
                cause = "queue"
        if cause:                                    # dropped, never recovered
            lost_random += cause == "random"
            lost_queue += cause == "queue"
            if detail:
                packets.append({"seq": seq, "t_first": send_t,
                                "sends": [(send_t, True, cause)],
                                "arrive": None, "ack": None, "rtt": None})
            continue
        arrive = out + d + noise.uniform(0, jit)
        ack = arrive + d + stack
        rtts[seq] = ack - send_t
        last_ack = max(last_ack, ack)
        if detail:
            packets.append({"seq": seq, "t_first": send_t,
                            "sends": [(send_t, False, None)],
                            "arrive": arrive, "ack": ack, "rtt": ack - send_t})

    metrics = _metrics("UDP", cfg, rtts, last_ack, 0, lost_random, lost_queue)
    return Run("UDP", cfg, metrics, packets)


# --------------------------------------------------------------------------- #
# TCP
# --------------------------------------------------------------------------- #
def simulate_tcp(cfg: SimConfig, detail: bool = True) -> Run:
    rng, noise = _loss_rng(cfg), _noise_rng(cfg, "TCP")
    d = cfg.delay_ms / 1000
    base_rtt = 2 * d
    recovery = max(base_rtt, cfg.min_rto_ms / 1000)  # detect + repair a loss
    stack = cfg.stack_overhead_ms / 1000
    jit = cfg.jitter_ms / 1000
    p = cfg.loss_pct / 100
    link = _Bottleneck(cfg)

    cwnd, ssthresh = 10.0, float(cfg.max_window)
    acked, last_ack = 0, 0.0
    pending: list = []                               # heap of (ack_time, seq)
    trace = [(0.0, cwnd, ssthresh)]
    rtts, packets, stalls = {}, [], []
    retx = lost_random = lost_queue = 0
    last_cut = -1e9

    def drain(limit: float):
        """Apply every ack that has arrived by `limit` to the window."""
        nonlocal cwnd, acked, last_ack
        while pending and pending[0][0] <= limit:
            at, _ = heapq.heappop(pending)
            acked += 1
            last_ack = max(last_ack, at)
            cwnd += 1 if cwnd < ssthresh else 1 / cwnd   # slow start / cong. avoidance
            cwnd = min(cwnd, cfg.max_window)
            trace.append((at, cwnd, ssthresh))

    t = 0.0
    for seq in range(cfg.packets):
        drain(t)
        while seq - acked >= int(cwnd):              # respect the congestion window
            t = max(t, pending[0][0])
            drain(t)
        first_ts, send_t = t, t
        sends, attempt = [], 0
        first_lost = rng.random() < p
        while True:
            cause, out = None, None
            if attempt == 0 and first_lost:
                cause = "random"
            else:
                out = link.offer(send_t)
                if out is None:
                    cause = "queue"
            if cause is None or attempt >= 25:
                sends.append((send_t, False, None))
                out = send_t if out is None else out
                break
            sends.append((send_t, True, cause))
            retx += 1
            lost_random += cause == "random"
            lost_queue += cause == "queue"
            if send_t - last_cut > base_rtt:         # multiplicative decrease, once per RTT
                ssthresh = max(cwnd / 2, 2.0)
                cwnd = ssthresh
                last_cut = send_t
                trace.append((send_t, cwnd, ssthresh))
            stalls.append((send_t, send_t + recovery))
            send_t += recovery                       # head-of-line stall
            drain(send_t)
            attempt += 1
        t = send_t + SEND_COST_S                     # the sender needs a moment per packet
        arrive = out + d + noise.uniform(0, jit)
        ack = arrive + d + stack + cfg.tcp_extra_rtt_ms / 1000
        heapq.heappush(pending, (ack, seq))
        rtts[seq] = ack - first_ts                   # includes any recovery stall
        if detail:
            packets.append({"seq": seq, "t_first": first_ts, "sends": sends,
                            "arrive": arrive, "ack": ack, "rtt": ack - first_ts})

    drain(float("inf"))
    metrics = _metrics("TCP", cfg, rtts, last_ack, retx, lost_random, lost_queue)
    return Run("TCP", cfg, metrics, packets, trace, stalls)


# --------------------------------------------------------------------------- #
# Convenience
# --------------------------------------------------------------------------- #
def simulate_pair(cfg: SimConfig, detail: bool = True):
    """Run TCP and UDP under identical conditions."""
    return simulate_tcp(cfg, detail), simulate_udp(cfg, detail)


def sweep(base: SimConfig, xvar: str, values) -> list[dict]:
    """Metrics rows for TCP and UDP while varying one parameter."""
    rows = []
    for v in values:
        cfg = base.with_(**{xvar: v})
        for run in simulate_pair(cfg, detail=False):
            rows.append(run.metrics | {"x": v})
    return rows


def animation_payload(tcp: Run, udp: Run, n: int) -> dict:
    """Compact, JSON-friendly timelines of the first `n` packets for the canvas."""
    d = tcp.cfg.delay_ms / 1000
    off = 2 * d                                       # TCP 3-way handshake before data

    def pack(run: Run, shift: float):
        pk = []
        for p in run.packets[:n]:
            pk.append([
                p["seq"],
                [[round(t + shift, 6), int(dr), 1 if c == "queue" else 0]
                 for t, dr, c in p["sends"]],
                None if p["arrive"] is None else round(p["arrive"] + shift, 6),
                None if p["ack"] is None else round(p["ack"] + shift, 6),
            ])
        end = 0.0
        for _, sends, arr, ack in pk:
            end = max(end, sends[-1][0] + d, arr or 0, ack or 0)
        return pk, end

    tpk, tend = pack(tcp, off)
    upk, uend = pack(udp, 0.0)
    cw = [[round(t + off, 6), round(c, 2)] for t, c, _ in tcp.cwnd_trace if t + off <= tend]
    stalls = [[round(a + off, 6), round(b + off, 6)] for a, b in tcp.stalls if b + off <= tend + 0.05]
    return {
        "d": d,
        "off": off,
        "maxw": tcp.cfg.max_window,
        "bandwidth": tcp.cfg.bandwidth_mbps,
        "buffer": tcp.cfg.buffer_pkts,
        "rate": udp.cfg.udp_rate,
        "end": max(tend, uend) * 1.04,
        "tcp": {"pk": tpk, "cwnd": cw, "stalls": stalls, "end": tend},
        "udp": {"pk": upk, "end": uend},
    }
