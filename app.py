"""What does reliability cost? - an interactive TCP vs UDP experiment.

Run locally:   streamlit run app.py
Deploy:        push this folder to GitHub and point Streamlit Community Cloud at app.py
"""

from __future__ import annotations

import statistics
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import viz
from simulator import SimConfig, animation_payload, simulate_pair, sweep

ROOT = Path(__file__).parent
REAL_CSV = ROOT / "results" / "benchmark_results.csv"
LAB = SimConfig()                                   # the conditions of the original benchmark

st.set_page_config(page_title="What does reliability cost? · TCP vs UDP", layout="centered",
                   initial_sidebar_state="collapsed")

# --------------------------------------------------------------------------- #
# Typography and page chrome
# --------------------------------------------------------------------------- #
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500&display=swap');
html, body, .stApp, .stApp *:not([data-testid="stIconMaterial"]):not(svg):not(path){font-family:'Inter',system-ui,-apple-system,'Segoe UI',sans-serif}
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], footer, #MainMenu,
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"]{display:none !important}
.block-container{max-width:1040px;padding:3.2rem 1.4rem 4rem}
.eyebrow{font-size:.76rem;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:#3987e5;margin-bottom:.9rem}
.title{font-size:clamp(2.3rem,5.6vw,3.7rem);font-weight:800;letter-spacing:-.035em;line-height:1.04;margin:0 0 1.1rem}
.lede{font-size:1.16rem;line-height:1.6;max-width:44rem;opacity:.78;margin:0 0 .4rem}
.sec{display:flex;align-items:center;gap:.8rem;margin:3.1rem 0 1rem;font-size:.74rem;font-weight:700;
     letter-spacing:.16em;text-transform:uppercase;opacity:.62}
.sec:after{content:"";flex:1;height:1px;background:currentColor;opacity:.25}
.note{font-size:.93rem;opacity:.68;line-height:1.55;margin:.2rem 0 1rem;max-width:46rem}
.stage-wrap{margin:.2rem 0 0}
/* result sentence */
.verdict{font-size:clamp(1.45rem,3vw,2.05rem);font-weight:700;letter-spacing:-.02em;line-height:1.25;margin:.2rem 0 .7rem}
.verdict b{font-weight:800}
.t{color:#3987e5}.u{color:#eb6834}
.sub{font-size:1rem;line-height:1.6;opacity:.72;max-width:46rem;margin:0 0 1.6rem}
/* ledger */
.ledger{display:grid;grid-template-columns:1.15fr 1.45fr 1.45fr 1.25fr;column-gap:1.6rem;font-size:.95rem;margin-top:.4rem}
.ledger>div{padding:.85rem 0;border-top:1px solid rgba(138,138,148,.28)}
.ledger .h{border-top:0;padding:.2rem 0 .5rem;font-size:.72rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;opacity:.65}
.ledger .h.t{color:#3987e5;opacity:1}.ledger .h.u{color:#eb6834;opacity:1}
.ledger .k{font-weight:600}
.ledger .v{font-family:'JetBrains Mono',ui-monospace,monospace !important;font-weight:500;font-size:1.12rem}
.ledger small{font-size:.74rem;opacity:.6;margin-left:.45rem;font-weight:500}
.ledger .bar{height:4px;border-radius:4px;margin-top:.55rem;background:rgba(138,138,148,.2)}
.ledger .bar i{display:block;height:100%;border-radius:4px}
.ledger .d{opacity:.7;font-size:.88rem}
@media(max-width:720px){.ledger{grid-template-columns:1fr 1fr 1fr;column-gap:.8rem;font-size:.85rem}.ledger .d,.ledger .h.d{display:none}}
/* method */
.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:2rem;margin-top:.4rem}
.cols h4{font-size:.95rem;margin:0 0 .4rem;font-weight:700}
.cols p{font-size:.92rem;line-height:1.6;opacity:.72;margin:0}
.fine{font-size:.85rem;opacity:.6;line-height:1.6;margin-top:2rem;border-top:1px solid rgba(138,138,148,.28);padding-top:1.1rem}
@media(max-width:720px){.cols{grid-template-columns:1fr;gap:1.2rem}}
/* controls */
[data-testid="stWidgetLabel"] p{font-size:.78rem !important;font-weight:600;letter-spacing:.02em;opacity:.75}
[data-testid="stExpander"] details{border:0 !important;border-top:1px solid rgba(138,138,148,.25) !important;border-radius:0 !important}
[data-testid="stExpander"] summary{padding-left:0 !important}
</style>
""", unsafe_allow_html=True)


def section(label: str):
    st.markdown(f'<div class="sec">{label}</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# State: network conditions, with scenario shortcuts
# --------------------------------------------------------------------------- #
DEFAULTS = dict(payload=1400, loss=2.0, delay=5, bw=0, buffer=50, packets=2000, udp_rate=4000,
                max_window=64, min_rto=20, seed=42, tcp_extra=5.5, n_anim=40)
SCENARIOS = {
    "Lab benchmark": dict(),
    "Clean LAN": dict(loss=0.0, delay=1),
    "Lossy Wi-Fi": dict(loss=5.0, delay=15),
    "Congested link": dict(loss=0.0, delay=20, bw=10, buffer=20, udp_rate=2000, n_anim=120),
    "Satellite": dict(loss=1.0, delay=250, udp_rate=2000, packets=1000),
}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
st.session_state.setdefault("scenario", "Lab benchmark")
st.session_state.setdefault("metric", "Throughput")
st.session_state.setdefault("xaxis", "Loss")


def apply_scenario():
    chosen = st.session_state.scenario
    if chosen:
        st.session_state.update(DEFAULTS | SCENARIOS[chosen])


def mark_custom():
    st.session_state.scenario = None


# --------------------------------------------------------------------------- #
# Cached computation
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False, max_entries=48)
def run_pair(cfg: dict):
    return simulate_pair(SimConfig(**cfg), detail=True)


@st.cache_data(show_spinner=False, max_entries=48)
def run_sweep(cfg: dict, xvar: str, values: tuple) -> pd.DataFrame:
    df = pd.DataFrame(sweep(SimConfig(**cfg), xvar, values))
    df["delivered_pct"] = 100 - df["packet_loss_pct"]
    return df


@st.cache_data(show_spinner=False)
def real_results() -> pd.DataFrame | None:
    if not REAL_CSV.exists():
        return None
    df = pd.read_csv(REAL_CSV)
    df["delivered_pct"] = 100 - df["packet_loss_pct"]
    return df


@st.cache_data(show_spinner=False)
def validate_model():
    """Compare the model with every real measurement."""
    real = real_results()
    if real is None:
        return None
    errs, exact = [], 0
    for _, r in real.iterrows():
        run = simulate_pair(SimConfig(payload=int(r.payload_bytes), loss_pct=float(r.sim_loss_pct),
                                      delay_ms=float(r.delay_ms), packets=int(r.packets_sent)), detail=False)
        m = (run[0] if r.protocol == "TCP" else run[1]).metrics
        errs.append(abs(m["throughput_mbps"] / r.throughput_mbps - 1) * 100)
        exact += m["packet_loss_pct"] == r.packet_loss_pct and m["retransmissions"] == r.retransmissions
    return len(real), exact, statistics.median(errs)


# --------------------------------------------------------------------------- #
# Header
# --------------------------------------------------------------------------- #
st.markdown("""
<div class="eyebrow">Network protocol lab</div>
<h1 class="title">What does reliability cost?</h1>
<p class="lede">TCP guarantees that every byte arrives, in order. UDP guarantees nothing and simply sends.
Set the conditions of a network, then watch the same traffic cross it under both protocols.</p>
""", unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# 1. Conditions
# --------------------------------------------------------------------------- #
section("The network")
st.segmented_control("Scenario", list(SCENARIOS), key="scenario", on_change=apply_scenario,
                     label_visibility="collapsed")
c1, c2, c3, c4 = st.columns(4, gap="large")
c1.slider("Packet loss", 0.0, 30.0, step=0.5, key="loss", format="%g %%", on_change=mark_custom,
          help="Share of packets the network randomly drops.")
c2.slider("One-way delay", 1, 300, key="delay", format="%d ms", on_change=mark_custom,
          help="Round-trip time is about twice this.")
c3.select_slider("Message size", [64, 128, 256, 512, 1024, 1400, 2048, 4096], key="payload",
                 format_func=lambda v: f"{v} B", on_change=mark_custom)
c4.select_slider("Bottleneck", [0, 1, 5, 10, 20, 50, 100, 1000], key="bw", on_change=mark_custom,
                 format_func=lambda v: "None" if v == 0 else f"{v} Mbps",
                 help="A finite-speed link with a small queue. None = unconstrained, like loopback.")
with st.expander("Fine-tune the model"):
    f1, f2, f3 = st.columns(3, gap="large")
    f1.slider("Messages per test", 200, 5000, step=100, key="packets", on_change=mark_custom)
    f2.slider("UDP send rate (packets/s)", 500, 20000, step=500, key="udp_rate", on_change=mark_custom)
    f3.slider("TCP maximum window (packets)", 8, 256, key="max_window", on_change=mark_custom)
    f1.slider("TCP minimum recovery time (ms)", 5, 200, key="min_rto", on_change=mark_custom)
    if st.session_state.bw:
        f2.slider("Router queue (packets)", 5, 300, key="buffer", on_change=mark_custom)
    f3.number_input("Random seed", 0, 99999, key="seed", on_change=mark_custom,
                    help="The same seed drops the same packets for both protocols.")
    f1.slider("Extra TCP ACK latency (ms)", 0.0, 10.0, step=0.5, key="tcp_extra", on_change=mark_custom,
              help="Calibrated to the real lab. Set 0 for an idealised TCP.")
    f2.slider("Packets shown in the animation", 10, 150, step=5, key="n_anim")

s = st.session_state
cfg = SimConfig(payload=s.payload, loss_pct=s.loss, delay_ms=s.delay, packets=s.packets,
                udp_rate=s.udp_rate, max_window=s.max_window, min_rto_ms=s.min_rto, seed=s.seed,
                bandwidth_mbps=float(s.bw), buffer_pkts=s.buffer, tcp_extra_rtt_ms=s.tcp_extra)
tcp, udp = run_pair(asdict(cfg))
tm, um = tcp.metrics, udp.metrics

# --------------------------------------------------------------------------- #
# 2. The experiment
# --------------------------------------------------------------------------- #
section("The experiment")
st.markdown('<p class="note">The same stream of messages, the same lost packets, the same clock. '
            'Each cell is one packet: it lights up when its acknowledgment returns, turns red if it is gone for '
            'good, and carries a white dot if TCP had to send it again. Press play, or drag the timeline.</p>',
            unsafe_allow_html=True)
components.html(viz.animation_html(animation_payload(tcp, udp, s.n_anim)), height=608)

# --------------------------------------------------------------------------- #
# 3. The result
# --------------------------------------------------------------------------- #
section("The result")


def speed_ratio() -> float:
    return tm["throughput_mbps"] / um["throughput_mbps"] if um["throughput_mbps"] else 1.0


ratio, lost, tcp_ok = speed_ratio(), um["packet_loss_pct"], 100 - tm["packet_loss_pct"]
stall = (f'Every lost packet stalls TCP for about one recovery period and halves its window: '
         f'{tm["retransmissions"]:,} retransmissions stretched the transfer to '
         f'{tm["transfer_time_s"] * 1000:,.0f} ms against {um["transfer_time_s"] * 1000:,.0f} ms for UDP.')
queue = (f'The bottleneck queue overflowed {um["lost_queue"]:,} times for UDP, which ignores congestion. '
         f'TCP noticed the losses, slowed down and resent them, so nothing was lost for good.')
if lost <= 0.5:
    if 0.9 <= ratio <= 1.1:
        head = (f'On this network the two are <b>almost equal</b>: TCP reaches <b class="t">{ratio:.0%}</b> of '
                f"UDP's speed and both deliver everything.")
        sub = "When nothing goes wrong, reliability is nearly free."
    elif ratio > 1.1:
        head = f'Neither protocol lost anything, and TCP is <b class="t">{ratio:.1f}× faster</b>.'
        sub = (f"UDP is held to its fixed pace of {cfg.udp_rate:,.0f} packets per second, while TCP's window lets it "
               f"send faster on a clean network. The UDP pace is a setting under Fine-tune the model.")
    else:
        head = f'UDP is <b class="u">{1 / ratio:.1f}× faster</b>, and neither protocol lost any data.'
        sub = (f'TCP is limited by its congestion window over a {tm["avg_rtt_ms"]:.0f} ms round trip; '
               f'UDP just keeps sending.')
else:
    lead = (f'TCP keeps pace with UDP (<b class="t">{ratio:.0%}</b> of its speed)' if 0.9 <= ratio <= 1.1 else
            f'TCP is <b class="t">{ratio:.1f}× faster</b>' if ratio > 1.1 else
            f'UDP is <b class="u">{1 / ratio:.1f}× faster</b>, but')
    if ratio >= 0.9:
        head = (f'{lead} and delivers <b class="t">{tcp_ok:.0f}%</b> of the data. '
                f'UDP drops <b class="u">{lost:.1f}%</b>.')
    else:
        head = f'{lead} it loses <b class="u">{lost:.1f}%</b> of the data. TCP delivers <b class="t">{tcp_ok:.0f}%</b>.'
    sub = queue if um["lost_queue"] else stall
st.markdown(f'<div class="verdict">{head}</div><p class="sub">{sub}</p>', unsafe_allow_html=True)


def rel(a, b, hi, lo, tol=0.05):
    if not b:
        return ""
    r = a / b
    return f"TCP {r:.1f}× {hi}" if r > 1 + tol else (f"TCP {1 / r:.1f}× {lo}" if r < 1 - tol else "about equal")


def row(label, tv, uv, unit, tn, un, note, bar=True, scale=None):
    top = scale or max(tn, un, 1e-9)
    b = (lambda v, c: f'<div class="bar"><i style="width:{min(100, 100 * v / top):.1f}%;background:{c}"></i></div>') if bar else (lambda v, c: "")
    return (f'<div class="k">{label}</div>'
            f'<div><span class="v">{tv}</span><small>{unit}</small>{b(tn, viz.COLORS["TCP"])}</div>'
            f'<div><span class="v">{uv}</span><small>{unit}</small>{b(un, viz.COLORS["UDP"])}</div>'
            f'<div class="d">{note}</div>')


rtt_gap = tm["avg_rtt_ms"] - um["avg_rtt_ms"]
rows = "".join([
    row("Throughput", f"{tm['throughput_mbps']:.2f}", f"{um['throughput_mbps']:.2f}", "Mbps",
        tm["throughput_mbps"], um["throughput_mbps"], rel(tm["throughput_mbps"], um["throughput_mbps"], "faster", "slower")),
    row("Time to finish", f"{tm['transfer_time_s'] * 1000:,.0f}", f"{um['transfer_time_s'] * 1000:,.0f}", "ms",
        tm["transfer_time_s"], um["transfer_time_s"], rel(tm["transfer_time_s"], um["transfer_time_s"], "longer", "shorter")),
    row("Round-trip time", f"{tm['avg_rtt_ms']:.1f}", f"{um['avg_rtt_ms']:.1f}", "ms",
        tm["avg_rtt_ms"], um["avg_rtt_ms"], "about equal" if abs(rtt_gap) < 0.3 else f"TCP {rtt_gap:+.1f} ms"),
    row("Jitter", f"{tm['jitter_ms']:.2f}", f"{um['jitter_ms']:.2f}", "ms",
        tm["jitter_ms"], um["jitter_ms"], rel(tm["jitter_ms"], um["jitter_ms"], "higher", "lower", tol=0.2)),
    row("Data delivered", f"{tcp_ok:.1f}", f"{100 - lost:.1f}", "%", tcp_ok, 100 - lost,
        "both complete" if lost < 0.05 else f"UDP loses {lost:.1f}%", scale=100),
    row("Retransmissions", f"{tm['retransmissions']:,}", "none", "", 0, 0,
        "UDP never resends" if tm["retransmissions"] else "nothing to resend", bar=False),
])
st.markdown(f'<div class="ledger"><div class="h">Measure</div><div class="h t">TCP</div><div class="h u">UDP</div>'
            f'<div class="h d">Difference</div>{rows}</div>', unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# 4. The trend
# --------------------------------------------------------------------------- #
section("How the gap grows")
m1, m2, m3, m4 = st.columns([2.5, 2, 1.2, 1.9], vertical_alignment="bottom")
metric = m1.segmented_control("Measure", ["Throughput", "Round trip", "Delivered"], key="metric") or "Throughput"
xaxis = m2.segmented_control("Against", ["Loss", "Size", "Delay"], key="xaxis") or "Loss"

X = {"Loss": ("loss_pct", "sim_loss_pct", (0, 0.5, 1, 2, 3, 5, 7.5, 10, 15, 20), "Packet loss", "%", cfg.loss_pct),
     "Size": ("payload", "payload_bytes", (64, 128, 256, 512, 1024, 1400, 2048, 4096), "Message size", " B", cfg.payload),
     "Delay": ("delay_ms", None, (1, 2, 5, 10, 20, 50, 100, 200), "One-way delay", " ms", cfg.delay_ms)}
xaxis = xaxis if xaxis in X else "Loss"
xfield, xreal, xvals, xtitle, xsuf, xcur = X[xaxis]
Y = {"Throughput": ("throughput_mbps", "Throughput (Mbps)", "Mbps", 2),
     "Round trip": ("avg_rtt_ms", "Round-trip time (ms)", "ms", 1),
     "Delivered": ("delivered_pct", "Data delivered (%)", "%", 1)}
yfield, ytitle, yunit, ydec = Y[metric if metric in Y else "Throughput"]

# overlay of real measurements: only meaningful under the original benchmark's conditions
real, real_view = real_results(), None
at_lab = all(getattr(cfg, k) == getattr(LAB, k) for k in
             ("delay_ms", "packets", "udp_rate", "max_window", "min_rto_ms", "seed", "bandwidth_mbps", "tcp_extra_rtt_ms"))
if real is not None and at_lab and xreal:
    sub_df = real[real.payload_bytes == cfg.payload] if xaxis == "Loss" else real[real.sim_loss_pct == cfg.loss_pct]
    real_view = sub_df.assign(x=sub_df[xreal]) if len(sub_df) else None
show_real = m4.toggle("Real measurements", key="show_real", disabled=real_view is None,
                      help="Diamonds are real TCP and UDP sockets measured by server.py and client.py. "
                           "Available when the conditions match the original benchmark.") and real_view is not None
log = m3.toggle("Log scale", key="logy", disabled=yfield == "delivered_pct")

df = run_sweep(asdict(cfg), xfield, tuple(sorted(set(xvals) | {xcur})))
st.plotly_chart(viz.trend_chart(df, "x", yfield, xtitle=xtitle, ytitle=ytitle, unit=yunit, current=xcur,
                                xsuffix=xsuf, decimals=ydec, log=log and yfield != "delivered_pct",
                                real=real_view if show_real else None),
                width="stretch", config={"displayModeBar": False})
st.markdown(f'<p class="note">Everything else stays at your settings above. The ringed points are where you are now.</p>',
            unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# 5. Method
# --------------------------------------------------------------------------- #
section("Method")
st.markdown("""
<div class="cols">
<div><h4>Same packets, same fate</h4><p>Both protocols run under identical, repeatable conditions with the same
random seed, so they lose exactly the same packets. Delay is added by holding each acknowledgment for twice the
one-way delay; loss is applied to the forward path.</p></div>
<div><h4>Two ways to handle a loss</h4><p>UDP never delivers a lost datagram and never recovers it. TCP stalls for one
recovery period, retransmits, and halves its congestion window, which then regrows one packet per round trip. Delivery stays at 100%
while speed and latency suffer.</p></div>
<div><h4>What is measured</h4><p>Throughput is delivered bytes ÷ transfer time. RTT runs from the first send to the returning
acknowledgment. Jitter is the mean difference between consecutive RTTs. Loss is (sent − delivered) ÷ sent.</p></div>
</div>
""", unsafe_allow_html=True)

val = validate_model()
proof = ""
if val:
    n, exact, med = val
    proof = (f"The simulation on this page reproduces {n} real socket measurements: it drops the same packets in "
             f"<b>{exact} of {n}</b> runs and its throughput is within <b>{med:.1f}%</b> (median) of what the sockets measured. ")
st.markdown(f'<div class="fine">{proof}To measure real sockets yourself, run <code>server.py</code> and <code>client.py</code> '
            f'from the repository. Prepared by Mohammed Reyadh · Department of Artificial Intelligence, '
            f'College of Computer Science and Information Technology, University of Anbar.</div>',
            unsafe_allow_html=True)
