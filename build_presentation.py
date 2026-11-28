"""Build Project_Presentation.pptx (10 slides) from the measured results.

All numbers quoted on the slides are read from results/benchmark_results.csv,
so re-running the benchmark and this script keeps the deck consistent.

Usage:
    python build_presentation.py
"""

import csv
import os

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# --------------------------------------------------------------------------- #
# Student details (edit here)
# --------------------------------------------------------------------------- #
STUDENT = "Mohammed Reyadh"
DEPARTMENT = "Department of Artificial Intelligence"
COLLEGE = "College of Computer Science and Information Technology"
UNIVERSITY = "University of Anbar"
COURSE = "Computer Networks  |  Course Project"

TITLE = "Practical TCP vs. UDP Performance Comparison Lab"
RESULTS = "results"
OUTPUT = "Project_Presentation.pptx"
REF = 1400  # reference payload for the loss experiments

NAVY = RGBColor(0x12, 0x2B, 0x47)
BLUE = RGBColor(0x1F, 0x4E, 0x79)
ORANGE = RGBColor(0xE0, 0x7A, 0x1F)
INK = RGBColor(0x22, 0x2B, 0x36)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
LIGHT = RGBColor(0xF3, 0xF5, 0xF8)
LINE = RGBColor(0xD5, 0xDB, 0xE3)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Calibri"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
SLIDE_W = 13.333


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def load_results():
    with open(os.path.join(RESULTS, "benchmark_results.csv")) as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in r:
            if k != "protocol" and r[k] != "":
                r[k] = float(r[k])
    return rows


ROWS = load_results()


def get(proto, payload, loss, key):
    for r in ROWS:
        if r["protocol"] == proto and r["payload_bytes"] == payload and r["sim_loss_pct"] == loss:
            return r[key]
    raise KeyError((proto, payload, loss, key))


PAYLOADS = sorted({r["payload_bytes"] for r in ROWS})
LOSSES = sorted({r["sim_loss_pct"] for r in ROWS})
MAX_LOSS = LOSSES[-1]
DELAY = ROWS[0]["delay_ms"]
PACKETS = int(ROWS[0]["packets_sent"])


# --------------------------------------------------------------------------- #
# Drawing helpers
# --------------------------------------------------------------------------- #
def text(slide, x, y, w, h, content, size=16, color=INK, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=6):
    """Add a text box. `content` is a string or a list of strings / (text, opts) runs."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    lines = content if isinstance(content, list) else [content]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing)
        runs = line if isinstance(line, tuple) and isinstance(line[0], tuple) else (
            (line, {}) if isinstance(line, str) else line,)
        for run_text, opts in runs:
            r = p.add_run()
            r.text = run_text
            f = r.font
            f.name = FONT
            f.size = Pt(opts.get("size", size))
            f.bold = opts.get("bold", bold)
            f.color.rgb = opts.get("color", color)
    return box


def bullets(slide, x, y, w, h, items, size=17, color=INK, gap=10):
    """Bulleted list; items may be strings or (bold_lead, rest) pairs."""
    lines = []
    for it in items:
        if isinstance(it, tuple):
            lines.append((("▪  ", {"color": ORANGE, "bold": True}),
                          (it[0], {"bold": True}), (it[1], {})))
        else:
            lines.append((("▪  ", {"color": ORANGE, "bold": True}), (it, {})))
    return text(slide, x, y, w, h, lines, size=size, color=color, spacing=gap)


def rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.08
    return s


def picture(slide, path, x, y, max_w, max_h):
    """Insert an image scaled to fit the box, centred inside it."""
    with Image.open(path) as im:
        ratio = im.width / im.height
    w, h = (max_w, max_w / ratio) if max_w / ratio <= max_h else (max_h * ratio, max_h)
    slide.shapes.add_picture(path, Inches(x + (max_w - w) / 2), Inches(y + (max_h - h) / 2),
                             Inches(w), Inches(h))


def content_slide(number, title, kicker):
    slide = prs.slides.add_slide(BLANK)
    rect(slide, 0, 0, SLIDE_W, 7.5, WHITE)
    rect(slide, 0, 0, 0.18, 7.5, NAVY)
    text(slide, 0.6, 0.38, 11, 0.3, kicker.upper(), size=12, color=ORANGE, bold=True)
    text(slide, 0.6, 0.68, 12, 0.7, title, size=30, color=NAVY, bold=True)
    rect(slide, 0.6, 1.42, 1.1, 0.05, ORANGE)
    text(slide, 0.6, 7.0, 9, 0.3, TITLE, size=10, color=MUTED)
    text(slide, 11.9, 7.0, 0.85, 0.3, f"{number} / 10", size=10, color=MUTED,
         align=PP_ALIGN.RIGHT)
    return slide


def card(slide, x, y, w, h, heading, body, accent=BLUE, body_size=14):
    rect(slide, x, y, w, h, LIGHT, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    rect(slide, x, y + 0.2, 0.07, h - 0.4, accent)
    text(slide, x + 0.3, y + 0.2, w - 0.5, 0.45, heading, size=17, color=accent, bold=True)
    text(slide, x + 0.3, y + 0.68, w - 0.5, h - 0.85, body, size=body_size, color=INK)


def table(slide, x, y, w, data, col_widths, row_h=0.42, size=13, header_fill=NAVY):
    rows, cols = len(data), len(data[0])
    shape = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w),
                                   Inches(row_h * rows))
    tbl = shape.table
    for i, cw in enumerate(col_widths):
        tbl.columns[i].width = Inches(cw)
    for r in range(rows):
        tbl.rows[r].height = Inches(row_h)
        for c in range(cols):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.12)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if r == 0 else (LIGHT if r % 2 else WHITE)
            p = cell.text_frame.paragraphs[0]
            p.text = ""
            run = p.add_run()
            run.text = str(data[r][c])
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = r == 0 or c == 0
            run.font.color.rgb = WHITE if r == 0 else INK
    return tbl


def stat(slide, x, y, w, value, label, color=BLUE):
    text(slide, x, y, w, 0.6, value, size=30, color=color, bold=True)
    text(slide, x, y + 0.62, w, 0.6, label, size=12, color=MUTED)


def notes(slide, content):
    slide.notes_slide.notes_text_frame.text = content


def pct_change(a, b):
    return 100 * (b - a) / a


# --------------------------------------------------------------------------- #
# Slide 1 - Title
# --------------------------------------------------------------------------- #
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, SLIDE_W, 7.5, NAVY)
rect(s, 0, 0, 0.18, 7.5, ORANGE)
text(s, 0.9, 1.0, 11, 0.4, COURSE.upper(), size=14, color=ORANGE, bold=True)
text(s, 0.9, 1.55, 11.5, 2.0, TITLE, size=44, color=WHITE, bold=True, spacing=0)
text(s, 0.9, 3.35, 11, 0.5,
     "An empirical benchmark of throughput, latency, jitter and packet loss "
     "under controlled network impairments", size=18, color=RGBColor(0xC9, 0xD6, 0xE6))
rect(s, 0.9, 4.35, 1.2, 0.05, ORANGE)
text(s, 0.9, 4.65, 11, 2.0, [
    (("Prepared by:  ", {"color": RGBColor(0xC9, 0xD6, 0xE6)}), (STUDENT, {"bold": True})),
    DEPARTMENT, COLLEGE, UNIVERSITY], size=17, color=WHITE, spacing=4)
notes(s, "Introduce yourself and the project: a hands-on lab that measures the real "
         "behaviour of TCP and UDP rather than repeating textbook claims.")

# --------------------------------------------------------------------------- #
# Slide 2 - Introduction & Motivation
# --------------------------------------------------------------------------- #
s = content_slide(2, "Introduction & Motivation", "Why measure?")
bullets(s, 0.6, 1.9, 6.7, 4.9, [
    ("Textbooks state the rules: ", "TCP is reliable, UDP is fast. They rarely show how "
     "large the difference is, or when it matters."),
    ("Real networks lose packets: ", "Wi-Fi, mobile and congested links routinely drop "
     "1-10 % of packets. Protocol choice decides what the application experiences."),
    ("Engineering needs numbers: ", "choosing a protocol for VoIP, gaming, streaming or "
     "file transfer should be based on measured trade-offs."),
    ("Repeatability: ", "a controlled lab reproduces the same loss pattern for both "
     "protocols, so the comparison is fair."),
], size=19, gap=16)
card(s, 7.7, 1.85, 5.0, 3.7, "Research questions", [
    "1.  How does payload size affect throughput for each protocol?",
    "2.  How does packet loss affect TCP vs. UDP throughput?",
    "3.  What does each protocol cost in latency and jitter?",
    "4.  Which protocol fits which real-world application?",
], accent=ORANGE, body_size=18)
notes(s, "Motivate the work: the goal is to quantify the reliability-vs-speed trade-off.")

# --------------------------------------------------------------------------- #
# Slide 3 - Architectural differences
# --------------------------------------------------------------------------- #
s = content_slide(3, "TCP vs. UDP: Architectural Differences", "Background")
table(s, 0.6, 1.8, 12.1, [
    ["Feature", "TCP (Transmission Control Protocol)", "UDP (User Datagram Protocol)"],
    ["Connection", "Connection-oriented (3-way handshake)", "Connectionless, no setup"],
    ["Reliability", "ACKs + retransmission, guaranteed delivery", "Best effort, lost datagrams stay lost"],
    ["Ordering", "In-order byte stream", "No ordering guarantee"],
    ["Flow / congestion control", "Sliding window, AIMD congestion control", "None; sender sets its own rate"],
    ["Header size", "20-60 bytes", "8 bytes"],
    ["Data unit", "Byte stream (segments)", "Independent datagrams"],
    ["Typical use", "Web, e-mail, file transfer, databases", "VoIP, gaming, live video, DNS"],
], [3.0, 4.55, 4.55], row_h=0.53, size=16)
text(s, 0.6, 6.3, 12.1, 0.6,
     "Trade-off: TCP buys reliability with extra round trips and waiting; "
     "UDP buys low, steady latency by accepting loss.", size=15, color=BLUE, bold=True)
notes(s, "Walk through the table. Emphasise that every TCP guarantee costs time.")

# --------------------------------------------------------------------------- #
# Slide 4 - System design & methodology
# --------------------------------------------------------------------------- #
s = content_slide(4, "Lab System Design & Methodology", "How the lab works")
boxes = [(0.6, "client.py", ["Generates messages,", "measures RTT,", "saves CSV / JSON"]),
         (4.75, "Impairment layer", ["Emulated delay & loss,", "same random seed", "for both protocols"]),
         (8.9, "server.py", ["TCP + UDP listeners,", "counts packets & seq,", "echoes timestamps"])]
for x, head, body in boxes:
    accent = ORANGE if head == "Impairment layer" else BLUE
    rect(s, x, 1.85, 3.8, 1.75, LIGHT, line=accent, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, x, 1.98, 3.8, 0.4, head, size=18, color=accent, bold=True, align=PP_ALIGN.CENTER)
    text(s, x, 2.45, 3.8, 1.1, body, size=15, color=INK, align=PP_ALIGN.CENTER, spacing=0)
for x in (4.4, 8.55):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(2.72),
                               Inches(x + 0.35), Inches(2.72))
    c.line.color.rgb = MUTED
    c.line.width = Pt(2.5)
    c.line._get_or_add_ln().append(
        c.line._get_or_add_ln().makeelement(
            "{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd",
            {"type": "triangle"}))
bullets(s, 0.6, 4.0, 6.3, 2.9, [
    ("Delay: ", f"server holds every ack for 2 x {DELAY:g} ms, adding {2 * DELAY:g} ms to each RTT."),
    ("UDP loss: ", "a 'lost' datagram is simply never delivered."),
    ("TCP loss: ", "sender stalls one recovery period, retransmits and halves its "
     "congestion window (AIMD), as real TCP does."),
], size=17, gap=12)
bullets(s, 7.2, 4.0, 5.5, 2.9, [
    ("Test grid: ", f"{len(PAYLOADS)} payloads x {len(LOSSES)} loss rates x 2 protocols "
     f"= {len(ROWS)} runs"),
    ("Per run: ", f"{PACKETS} messages, timestamps echoed by the server"),
    ("Payloads: ", ", ".join(f"{int(p)}" for p in PAYLOADS) + " bytes"),
    ("Loss rates: ", ", ".join(f"{l:g}%" for l in LOSSES)),
], size=17, gap=12)
notes(s, "Explain the three components and why impairments are emulated: it makes the "
         "experiment repeatable on localhost or any lab LAN without special tools.")

# --------------------------------------------------------------------------- #
# Slide 5 - Metrics
# --------------------------------------------------------------------------- #
s = content_slide(5, "Measured Performance Metrics", "Definitions & formulas")
metrics = [
    ("Throughput", "Throughput = (delivered bytes x 8) / transfer time\n\n"
                   "Reported in Mbps and KB/s. Only data acknowledged by the server counts."),
    ("Latency (RTT)", "RTT_i = t_ack_received - t_sent\n\n"
                      "The server echoes the client's own timestamp, so no clock sync is needed."),
    ("Jitter", "Jitter = mean | RTT_i - RTT_(i-1) |\n\n"
               "Variation between consecutive packets (RFC 3550 idea). Critical for voice/video."),
    ("Packet loss", "Loss % = (sent - delivered) / sent x 100\n\n"
                    "Cross-checked with the server's own received-packet counter."),
]
for i, (head, body) in enumerate(metrics):
    x = 0.6 + (i % 2) * 6.15
    y = 1.85 + (i // 2) * 2.5
    card(s, x, y, 5.95, 2.3, head, body, accent=BLUE if i % 3 == 0 else ORANGE, body_size=16)
notes(s, "Define each metric precisely; examiners often ask how RTT is measured.")

# --------------------------------------------------------------------------- #
# Slide 6 - Experiment 1
# --------------------------------------------------------------------------- #
s = content_slide(6, "Experiment 1: Payload Size Impact", "Results")
picture(s, os.path.join(RESULTS, "throughput_vs_payload.png"), 0.5, 1.75, 7.6, 5.1)
small, big = PAYLOADS[0], PAYLOADS[-1]
tcp_gain = get("TCP", big, 0, "throughput_mbps") / get("TCP", small, 0, "throughput_mbps")
stat(s, 8.5, 1.85, 4.2, f"{tcp_gain:.0f}x",
     f"TCP throughput gain from {int(small)} B to {int(big)} B payloads")
bullets(s, 8.5, 3.1, 4.3, 3.8, [
    "Throughput grows almost linearly with payload size: per-message cost "
    "(system call, header, ack) is fixed, so bigger messages carry more data per cost.",
    f"Small {int(small)} B messages waste most of the capacity on overhead.",
    "With no loss, TCP's window lets it keep more data in flight than our paced UDP "
    "sender, so TCP is faster here.",
], size=16, gap=12)
notes(s, "Key point: overhead per packet dominates small payloads, for both protocols.")

# --------------------------------------------------------------------------- #
# Slide 7 - Experiment 2
# --------------------------------------------------------------------------- #
s = content_slide(7, "Experiment 2: Packet Loss & Congestion Impact", "Results")
picture(s, os.path.join(RESULTS, "throughput_vs_loss.png"), 0.5, 1.7, 6.1, 3.75)
picture(s, os.path.join(RESULTS, "packet_loss_comparison.png"), 6.75, 1.7, 6.1, 3.75)
t0, t1 = get("TCP", REF, 0, "throughput_mbps"), get("TCP", REF, MAX_LOSS, "throughput_mbps")
u0, u1 = get("UDP", REF, 0, "throughput_mbps"), get("UDP", REF, MAX_LOSS, "throughput_mbps")
stat(s, 0.7, 5.6, 2.8, f"{pct_change(t0, t1):.0f}%", f"TCP throughput at {MAX_LOSS:g}% loss")
stat(s, 3.5, 5.6, 2.8, f"{pct_change(u0, u1):.0f}%", f"UDP throughput at {MAX_LOSS:g}% loss",
     color=ORANGE)
text(s, 6.75, 5.6, 6.0, 1.3, [
    f"TCP delivered 100% of data but needed {int(get('TCP', REF, MAX_LOSS, 'retransmissions'))} "
    f"retransmissions; every loss halved its window.",
    f"UDP kept its speed but silently lost {get('UDP', REF, MAX_LOSS, 'packet_loss_pct'):.1f}% "
    f"of datagrams."], size=15, spacing=8)
notes(s, "This is the central result: TCP converts loss into lower throughput, "
         "UDP converts loss into missing data.")

# --------------------------------------------------------------------------- #
# Slide 8 - Latency & jitter
# --------------------------------------------------------------------------- #
s = content_slide(8, "Latency & Jitter Analysis", "Results")
picture(s, os.path.join(RESULTS, "latency_jitter_comparison.png"), 0.5, 1.7, 12.3, 3.6)
jt, ju = get("TCP", REF, MAX_LOSS, "jitter_ms"), get("UDP", REF, MAX_LOSS, "jitter_ms")
card(s, 0.6, 5.45, 5.95, 1.45, "Real-time apps (VoIP, gaming)",
     f"At {MAX_LOSS:g}% loss TCP jitter reached {jt:.2f} ms vs. {ju:.2f} ms for UDP. "
     "Late audio is useless, so UDP plus concealment wins.", accent=ORANGE, body_size=13)
card(s, 6.75, 5.45, 5.95, 1.45, "File transfer, web, databases",
     "Every byte must arrive. A little extra latency is acceptable, so TCP's "
     "retransmissions are the right trade.", accent=BLUE, body_size=13)
notes(s, "Head-of-line blocking: one lost TCP segment delays every segment behind it.")

# --------------------------------------------------------------------------- #
# Slide 9 - Wireshark
# --------------------------------------------------------------------------- #
s = content_slide(9, "Wireshark Packet Inspection Guide", "Packet-level verification")
table(s, 0.6, 1.8, 6.5, [
    ["Display filter", "What it shows"],
    ["tcp.port == 5001", "All TCP benchmark traffic"],
    ["tcp.flags.syn == 1", "3-way handshake (SYN, SYN-ACK)"],
    ["tcp.analysis.retransmission", "Retransmitted segments"],
    ["tcp.analysis.flags", "Dup ACKs, zero window, etc."],
    ["udp.port == 5002", "All UDP datagrams"],
    ["tcp.flags.fin == 1", "Connection teardown"],
], [3.4, 3.1], row_h=0.62, size=15)
bullets(s, 7.5, 1.85, 5.2, 4.9, [
    ("Handshake: ", "SYN -> SYN-ACK -> ACK before any TCP data; UDP sends data in the first packet."),
    ("ACKs: ", "TCP ACK numbers advance with every segment; UDP has none at transport level."),
    ("Header overhead: ", "TCP header 20+ bytes vs. UDP 8 bytes, visible in each frame's details."),
    ("Capture tip: ", "on one machine capture the loopback interface (lo / Npcap Loopback)."),
], size=17, gap=14)
text(s, 0.6, 6.35, 12.1, 0.5,
     "Tip: Statistics > Conversations and Statistics > I/O Graphs compare TCP and UDP "
     "volume side by side.", size=15, color=BLUE, bold=True)
notes(s, "Live demo option: start a capture, run one test, then apply the filters.")

# --------------------------------------------------------------------------- #
# Slide 10 - Conclusion
# --------------------------------------------------------------------------- #
s = content_slide(10, "Conclusion & Protocol Selection Guidelines", "Summary")
bullets(s, 0.6, 1.85, 5.6, 4.8, [
    "TCP guarantees delivery, but its throughput collapses as loss rises "
    f"({pct_change(t0, t1):.0f}% at {MAX_LOSS:g}% loss).",
    f"UDP keeps steady speed and latency but loses data in proportion to the network loss.",
    "Larger payloads raise throughput for both protocols by spreading fixed overhead.",
    "Loss turns into jitter for TCP (head-of-line blocking), not for UDP.",
], size=18, gap=16)
table(s, 6.6, 1.85, 6.1, [
    ["Application", "Choose", "Reason"],
    ["File transfer / web", "TCP", "Every byte must arrive"],
    ["Database / e-mail", "TCP", "Correctness first"],
    ["VoIP / video calls", "UDP", "Low jitter beats completeness"],
    ["Online gaming", "UDP", "Fresh state matters most"],
    ["Live streaming", "UDP / QUIC", "Timeliness + own recovery"],
    ["DNS queries", "UDP", "Single small request/reply"],
], [2.0, 1.25, 2.85], row_h=0.56, size=15)
text(s, 6.6, 5.95, 6.1, 0.9,
     "Rule of thumb: if late data is useless, use UDP; if missing data is "
     "unacceptable, use TCP.", size=15, color=BLUE, bold=True)
notes(s, "Close with the rule of thumb and invite questions.")

prs.save(OUTPUT)
print(f"Saved {OUTPUT} ({len(prs.slides)} slides)")
