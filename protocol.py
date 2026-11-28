"""Wire format shared by server.py and client.py.

Every application message starts with a fixed 23-byte header and is padded
with filler bytes up to the requested message ("payload") size:

    kind (B) | test_id (I) | seq (I) | send_ts (d) | delay_ms (H) | msg_len (I)

The server answers each data message with a 33-byte acknowledgment that
echoes the client's timestamp, so the client can compute RTT without any
clock synchronisation between the two machines:

    kind (B) | test_id (I) | seq (I) | echoed_ts (d) | rx_packets (Q) | rx_bytes (Q)
"""

import struct

HEADER = struct.Struct("!BIIdHI")
ACK = struct.Struct("!BIIdQQ")

KIND_DATA = 0   # benchmark message
KIND_END = 1    # end-of-test marker; server replies with its counters
KIND_ACK = 2    # acknowledgment of one data message
KIND_STATS = 3  # reply to KIND_END


def build_message(kind, test_id, seq, ts, delay_ms, msg_len):
    """Return one message of exactly msg_len bytes (header + zero padding)."""
    msg_len = max(msg_len, HEADER.size)
    header = HEADER.pack(kind, test_id, seq, ts, delay_ms, msg_len)
    return header + bytes(msg_len - HEADER.size)


def recv_exact(sock, n):
    """Read exactly n bytes from a TCP socket, or return None on close."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)
