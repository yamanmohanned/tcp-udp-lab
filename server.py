"""TCP + UDP benchmark server.

Listens on a TCP port and a UDP port at the same time (one thread each),
counts every message it receives, tracks sequence numbers, and sends a small
acknowledgment back for each message. Acks are released after the round-trip
delay requested by the client, which emulates network propagation delay
without blocking the receive path.

Usage:
    python server.py --host 0.0.0.0 --tcp-port 5001 --udp-port 5002
"""

import argparse
import heapq
import itertools
import socket
import threading
import time

from protocol import (ACK, HEADER, KIND_ACK, KIND_DATA, KIND_END, KIND_STATS,
                      recv_exact)

BUFFER_SIZE = 4 * 1024 * 1024


class SessionStats:
    """Per-test counters kept by the server."""

    def __init__(self, proto, test_id):
        self.proto = proto
        self.test_id = test_id
        self.packets = 0
        self.bytes = 0
        self.highest_seq = -1
        self.out_of_order = 0
        self.seen = set()
        self.duplicates = 0

    def record(self, seq, size):
        if seq in self.seen:
            self.duplicates += 1
            return
        self.seen.add(seq)
        self.packets += 1
        self.bytes += size
        if seq < self.highest_seq:
            self.out_of_order += 1
        self.highest_seq = max(self.highest_seq, seq)

    def summary(self):
        expected = self.highest_seq + 1
        gaps = max(expected - self.packets, 0)
        return (f"[{self.proto}] test {self.test_id}: {self.packets} pkts, "
                f"{self.bytes / 1024:.1f} KB, highest seq {self.highest_seq}, "
                f"gaps {gaps}, out-of-order {self.out_of_order}, "
                f"duplicates {self.duplicates}")


class DelayedSender:
    """Sends acks after a delay using a time-ordered queue and one worker thread."""

    def __init__(self):
        self.queue = []
        self.counter = itertools.count()
        self.cond = threading.Condition()
        threading.Thread(target=self._run, daemon=True).start()

    def schedule(self, delay_s, send_fn, data):
        with self.cond:
            heapq.heappush(self.queue, (time.perf_counter() + delay_s,
                                        next(self.counter), send_fn, data))
            self.cond.notify()

    def _run(self):
        while True:
            with self.cond:
                while not self.queue:
                    self.cond.wait()
                due, _, send_fn, data = self.queue[0]
                wait = due - time.perf_counter()
                if wait > 0:
                    self.cond.wait(timeout=wait)
                    continue
                heapq.heappop(self.queue)
            try:
                send_fn(data)
            except OSError:
                pass  # peer went away; nothing to acknowledge


def handle_tcp_client(conn, addr, sender):
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    send_lock = threading.Lock()

    def send(data):
        with send_lock:
            conn.sendall(data)

    stats = None
    try:
        while True:
            header = recv_exact(conn, HEADER.size)
            if header is None:
                break
            kind, test_id, seq, ts, delay_ms, msg_len = HEADER.unpack(header)
            if msg_len > HEADER.size and recv_exact(conn, msg_len - HEADER.size) is None:
                break
            if stats is None or stats.test_id != test_id:
                stats = SessionStats("TCP", test_id)
            if kind == KIND_DATA:
                stats.record(seq, msg_len)
                ack = ACK.pack(KIND_ACK, test_id, seq, ts, stats.packets, stats.bytes)
                sender.schedule(2 * delay_ms / 1000, send, ack)
            elif kind == KIND_END:
                # Sent after the last ack would be released, so order is preserved.
                reply = ACK.pack(KIND_STATS, test_id, seq, ts, stats.packets, stats.bytes)
                sender.schedule(2 * delay_ms / 1000, send, reply)
                print(stats.summary(), flush=True)
    except (ConnectionResetError, OSError):
        pass
    finally:
        time.sleep(0.5)  # let queued acks drain before closing
        conn.close()


def tcp_listener(host, port, sender):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(16)
    print(f"TCP listening on {host}:{port}", flush=True)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_tcp_client, args=(conn, addr, sender),
                         daemon=True).start()


def udp_listener(host, port, sender):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, BUFFER_SIZE)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, BUFFER_SIZE)
    sock.bind((host, port))
    print(f"UDP listening on {host}:{port}", flush=True)
    sessions = {}
    while True:
        data, addr = sock.recvfrom(65535)
        if len(data) < HEADER.size:
            continue
        kind, test_id, seq, ts, delay_ms, msg_len = HEADER.unpack_from(data)
        key = (addr, test_id)
        stats = sessions.setdefault(key, SessionStats("UDP", test_id))
        delay_s = 2 * delay_ms / 1000

        def send(payload, addr=addr):
            sock.sendto(payload, addr)

        if kind == KIND_DATA:
            stats.record(seq, len(data))
            ack = ACK.pack(KIND_ACK, test_id, seq, ts, stats.packets, stats.bytes)
            sender.schedule(delay_s, send, ack)
        elif kind == KIND_END:
            reply = ACK.pack(KIND_STATS, test_id, seq, ts, stats.packets, stats.bytes)
            sender.schedule(delay_s, send, reply)
            if seq == 0:  # client repeats END for robustness; log only once
                print(stats.summary(), flush=True)


def main():
    parser = argparse.ArgumentParser(description="TCP/UDP benchmark server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--tcp-port", type=int, default=5001)
    parser.add_argument("--udp-port", type=int, default=5002)
    args = parser.parse_args()

    sender = DelayedSender()
    threading.Thread(target=tcp_listener, args=(args.host, args.tcp_port, sender),
                     daemon=True).start()
    threading.Thread(target=udp_listener, args=(args.host, args.udp_port, sender),
                     daemon=True).start()
    print("Server running. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
