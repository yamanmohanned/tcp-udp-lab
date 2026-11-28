"""TCP vs UDP Performance Lab - interactive Streamlit app.

Run locally:   streamlit run app.py
Deploy:        push this folder to GitHub and point Streamlit Community Cloud at app.py
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import viz
from simulator import SimConfig, animation_payload, simulate_pair, sweep

ROOT = Path(__file__).parent
REAL_CSV = ROOT / "results" / "benchmark_results.csv"
PLOT_CFG = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]}

st.set_page_config(page_title="TCP vs UDP Lab", page_icon="📡", layout="wide")

# --------------------------------------------------------------------------- #
# Styling (theme-aware: only uses translucent neutrals and the two series colours)
# --------------------------------------------------------------------------- #
st.markdown("""
<style>
  .block-container{padding-top:2.2rem;max-width:1280px}
  .kpi{border:1px solid rgba(137,135,129,.35);border-radius:12px;padding:14px 16px;height:100%}
  .kpi .t{font-size:.82rem;opacity:.75;margin-bottom:8px;letter-spacing:.02em}
  .kpi .r{display:flex;align-items:baseline;gap:6px;line-height:1.4;white-space:nowrap}
  .kpi .r b{font-size:1.35rem;font-variant-numeric:tabular-nums}
  .kpi .r span{font-size:.78rem;opacity:.7}
  .kpi .r .p{margin-left:auto;font-size:.72rem;letter-spacing:.06em;opacity:.6}
  .kpi .tag{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:2px}
  .kpi .n{font-size:.78rem;opacity:.65;margin-top:8px}
  .verdict{border-left:4px solid #2a78d6;padding:10px 16px;border-radius:0 10px 10px 0;
           background:rgba(137,135,129,.10);margin:6px 0 18px;font-size:1.02rem}
  .hero{font-size:1.05rem;opacity:.8;margin:-6px 0 14px}
</style>
""", unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# Scenario controls (sidebar) with presets
# --------------------------------------------------------------------------- #
DEFAULTS = dict(payload=1400, loss=2.0, delay=5, bw=0, buffer=50, packets=2000, udp_rate=4000,
                max_window=64, min_rto=20, seed=42, tcp_extra=5.5, stack=0.5, jitter=0.3)
PRESETS = {
    "Lab default (loopback)": dict(),
    "Clean wired LAN": dict(loss=0.0, delay=1, payload=1400),
    "Lossy Wi-Fi": dict(loss=5.0, delay=15, payload=1400),
    "Congested 10 Mbps link": dict(loss=0.0, delay=20, bw=10, buffer=20, udp_rate=2000, payload=1400),
    "Satellite link": dict(loss=1.0, delay=250, payload=1400, udp_rate=2000, packets=1000),
}
PRESET_NOTES = {
    "Lab default (loopback)": "The exact conditions of the original benchmark.",
    "Clean wired LAN": "No loss, tiny delay: the two protocols are almost equal.",
    "Lossy Wi-Fi": "5% loss and 15 ms delay: TCP pays for reliability.",
    "Congested 10 Mbps link": "UDP floods a small pipe; watch the queue overflow.",
    "Satellite link": "Huge delay: the congestion window ramps up slowly.",
}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
st.session_state.setdefault("preset", "Lab default (loopback)")


def apply_preset():
    st.session_state.update(DEFAULTS | PRESETS[st.session_state.preset])


with st.sidebar:
    st.header("Scenario")
    st.selectbox("Preset", list(PRESETS), key="preset", on_change=apply_preset)
    st.caption(PRESET_NOTES[st.session_state.preset])
    st.select_slider("Message size (bytes)", [64, 128, 256, 512, 1024, 1400, 2048, 4096], key="payload")
    st.slider("Packet loss (%)", 0.0, 30.0, step=0.5, key="loss",
              help="Random loss on the forward path. TCP recovers it, UDP does not.")
    st.slider("One-way delay (ms)", 1, 300, key="delay",
              help="Round-trip time is about twice this value.")
    st.select_slider("Bottleneck bandwidth", [0, 1, 5, 10, 20, 50, 100, 1000], key="bw",
                     format_func=lambda v: "Unlimited" if v == 0 else f"{v} Mbps",
                     help="A finite link with a drop-tail queue. Unlimited = loopback.")
    if st.session_state.bw:
        st.slider("Router buffer (packets)", 5, 300, key="buffer")
    with st.expander("More settings"):
        st.slider("Messages per test", 200, 5000, step=100, key="packets")
        st.slider("UDP send rate (packets/s)", 500, 20000, step=500, key="udp_rate")
        st.slider("TCP max window (packets)", 8, 256, key="max_window")
        st.slider("TCP min loss-recovery time (ms)", 5, 200, key="min_rto")
        st.number_input("Random seed", 0, 99999, key="seed",
                        help="Same seed = same packets lost, for both protocols.")
        st.slider("Extra TCP ACK latency (ms)", 0.0, 10.0, step=0.5, key="tcp_extra",
                  help="Calibrated to the real lab. Set 0 for an idealised TCP.")
    st.divider()
    st.caption("Everything runs in your browser session: no sockets, no setup. "
               "The model is validated against real socket measurements in the "
               "**Real lab results** tab.")


def current_cfg() -> SimConfig:
    s = st.session_state
    return SimConfig(payload=s.payload, loss_pct=s.loss, delay_ms=s.delay, packets=s.packets,
                     udp_rate=s.udp_rate, max_window=s.max_window, min_rto_ms=s.min_rto,
                     seed=s.seed, bandwidth_mbps=float(s.bw), buffer_pkts=s.buffer,
                     stack_overhead_ms=s.stack, jitter_ms=s.jitter, tcp_extra_rtt_ms=s.tcp_extra)


cfg = current_cfg()


def is_dark() -> bool:
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


@st.cache_data(show_spinner=False, max_entries=48)
def run_pair(cfg_dict: dict):
    return simulate_pair(SimConfig(**cfg_dict), detail=True)


@st.cache_data(show_spinner=False, max_entries=32)
def run_sweep(cfg_dict: dict, xvar: str, values: tuple) -> pd.DataFrame:
    return pd.DataFrame(sweep(SimConfig(**cfg_dict), xvar, values))


@st.cache_data(show_spinner=False, max_entries=8)
def run_ratio_grid(cfg_dict: dict, losses: tuple, payloads: tuple) -> dict:
    base = SimConfig(**cfg_dict)
    grid = {}
    for pl in payloads:
        for lo in losses:
            tcp, udp = simulate_pair(base.with_(payload=pl, loss_pct=lo), detail=False)
            u = udp.metrics["throughput_mbps"]
            grid[(pl, lo)] = 100 * tcp.metrics["throughput_mbps"] / u if u else 0.0
    return grid


def kpi(title, tcp_val, udp_val, unit, note=""):
    st.markdown(f"""
<div class="kpi"><div class="t">{title}</div>
  <div class="r"><i class="tag" style="background:{viz.COLORS['TCP']}"></i><b>{tcp_val}</b><span>{unit}</span><span class="p">TCP</span></div>
  <div class="r"><i class="tag" style="background:{viz.COLORS['UDP']}"></i><b>{udp_val}</b><span>{unit}</span><span class="p">UDP</span></div>
  <div class="n">{note or "&nbsp;"}</div></div>""", unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# Header
# --------------------------------------------------------------------------- #
st.title("📡 TCP vs UDP Performance Lab")
st.markdown('<div class="hero">Watch both protocols carry the same traffic over the same network, '
            'and see exactly where reliability costs speed.</div>', unsafe_allow_html=True)

tab_live, tab_cmp, tab_real, tab_how = st.tabs(
    ["▶  Live simulation", "📊  Compare scenarios", "🧪  Real lab results", "📖  How it works"])

# =========================================================================== #
# Tab 1 - live simulation
# =========================================================================== #
with tab_live:
    tcp, udp = run_pair(asdict(cfg))
    tm, um = tcp.metrics, udp.metrics

    ratio = 100 * tm["throughput_mbps"] / um["throughput_mbps"] if um["throughput_mbps"] else 0
    cause = ""
    if um["lost_queue"]:
        cause = (f" The router queue overflowed: UDP lost {um['lost_queue']} packets to congestion, "
                 f"while TCP slowed itself down to avoid it.")
    st.markdown(
        f'<div class="verdict"><b>TCP delivered {tm["packets_delivered"]:,} of {tm["packets_sent"]:,} '
        f'packets ({100 - tm["packet_loss_pct"]:.0f}%) at {ratio:.0f}% of UDP\'s speed.</b> '
        f'UDP finished in {um["transfer_time_s"] * 1000:,.0f} ms but lost {um["packet_loss_pct"]:.1f}% '
        f'of the data. TCP needed {tm["transfer_time_s"] * 1000:,.0f} ms and made '
        f'{tm["retransmissions"]:,} retransmissions.{cause}</div>', unsafe_allow_html=True)

    c = st.columns(4)
    with c[0]:
        kpi("Throughput", f"{tm['throughput_mbps']:.2f}", f"{um['throughput_mbps']:.2f}", "Mbps",
            f"TCP keeps {ratio:.0f}% of UDP's rate")
    with c[1]:
        kpi("Average RTT", f"{tm['avg_rtt_ms']:.1f}", f"{um['avg_rtt_ms']:.1f}", "ms",
            f"TCP worst case {tm['max_rtt_ms']:.0f} ms")
    with c[2]:
        kpi("Jitter", f"{tm['jitter_ms']:.2f}", f"{um['jitter_ms']:.2f}", "ms",
            "Variation between consecutive RTTs")
    with c[3]:
        kpi("Data delivered", f"{100 - tm['packet_loss_pct']:.1f}", f"{100 - um['packet_loss_pct']:.1f}", "%",
            "TCP retransmits until everything arrives")

    st.subheader("Packets in flight")
    cc = st.columns([3, 1])
    with cc[0]:
        st.caption("Both protocols send the same stream through the same network and lose the same "
                   "packets. Press play, change the speed, or drag the timeline to scrub.")
    with cc[1]:
        n_anim = st.slider("Packets animated", 10, 120, 40, step=5, label_visibility="collapsed",
                           help="How many packets to show in the animation")
    components.html(viz.animation_html(animation_payload(tcp, udp, n_anim), dark=is_dark(), height=560),
                    height=570)

    st.subheader("What the whole test looked like")
    g1, g2 = st.columns(2)
    with g1:
        st.plotly_chart(viz.rtt_timeline(tcp, udp), width="stretch", config=PLOT_CFG)
    with g2:
        st.plotly_chart(viz.goodput_chart(tcp, udp), width="stretch", config=PLOT_CFG)
    st.plotly_chart(viz.cwnd_chart(tcp), width="stretch", config=PLOT_CFG)

    with st.expander("All numbers for this scenario"):
        table = pd.DataFrame([tm, um]).set_index("protocol").T
        st.dataframe(table, width="stretch")

# =========================================================================== #
# Tab 2 - compare scenarios
# =========================================================================== #
SWEEPS = {
    "Packet loss (%)": ("loss_pct", (0, 1, 2, 3, 5, 7.5, 10, 15, 20), "Simulated packet loss (%)"),
    "Message size (bytes)": ("payload", (64, 128, 256, 512, 1024, 1400, 2048, 4096), "Message size (bytes)"),
    "One-way delay (ms)": ("delay_ms", (1, 5, 10, 20, 50, 100, 200), "One-way delay (ms)"),
    "Bottleneck bandwidth (Mbps)": ("bandwidth_mbps", (1, 2, 5, 10, 20, 50, 100), "Bottleneck bandwidth (Mbps)"),
    "UDP send rate (packets/s)": ("udp_rate", (500, 1000, 2000, 4000, 8000, 16000), "UDP send rate (packets/s)"),
}
with tab_cmp:
    st.markdown("Pick one thing to vary. Every other setting comes from the sidebar.")
    choice = st.radio("Vary", list(SWEEPS), horizontal=True, label_visibility="collapsed")
    xvar, values, xlabel = SWEEPS[choice]
    with st.spinner("Simulating…"):
        df = run_sweep(asdict(cfg), xvar, values)
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.compare_chart(df, "x", "throughput_mbps", "Throughput", xlabel, "Mbps"),
                        width="stretch", config=PLOT_CFG)
    with b:
        st.plotly_chart(viz.compare_chart(df, "x", "avg_rtt_ms", "Average round-trip time", xlabel, "ms"),
                        width="stretch", config=PLOT_CFG)
    a, b = st.columns(2)
    with a:
        st.plotly_chart(viz.compare_chart(df, "x", "jitter_ms", "Jitter", xlabel, "ms"),
                        width="stretch", config=PLOT_CFG)
    with b:
        st.plotly_chart(viz.compare_chart(df, "x", "packet_loss_pct", "Data lost at the application",
                                          xlabel, "% of packets"), width="stretch", config=PLOT_CFG)

    st.subheader("Where does TCP hurt the most?")
    losses, payloads = (0, 1, 2, 5, 10, 20), (64, 256, 1024, 1400, 4096)
    with st.spinner("Simulating the grid…"):
        grid = run_ratio_grid(asdict(cfg), losses, payloads)
    st.plotly_chart(viz.ratio_heatmap(grid, losses, payloads), width="stretch", config=PLOT_CFG)
    st.caption("Dark = TCP keeps most of UDP's speed. Light = loss recovery is eating the throughput.")
    with st.expander("Data table and download"):
        st.dataframe(df, width="stretch")
        st.download_button("Download CSV", df.to_csv(index=False), "sweep.csv", "text/csv")

# =========================================================================== #
# Tab 3 - real measurements + model validation
# =========================================================================== #
REQUIRED = {"protocol", "payload_bytes", "sim_loss_pct", "throughput_mbps", "avg_rtt_ms",
            "jitter_ms", "packet_loss_pct"}
with tab_real:
    st.markdown("These numbers were measured with real TCP and UDP sockets by `server.py` and "
                "`client.py`. Upload your own `benchmark_results.csv` to explore a different run.")
    up = st.file_uploader("Your own benchmark_results.csv (optional)", type="csv")
    real = None
    try:
        if up is not None:
            real = pd.read_csv(up)
        elif REAL_CSV.exists():
            real = pd.read_csv(REAL_CSV)
    except Exception as exc:                      # noqa: BLE001 - show any parse problem
        st.error(f"Could not read the CSV: {exc}")
    if real is None:
        st.info("No results found. Run the real lab (see *How it works*) or upload a CSV.")
    elif not REQUIRED <= set(real.columns):
        st.error(f"The CSV is missing columns: {', '.join(sorted(REQUIRED - set(real.columns)))}")
    else:
        pls = sorted(real.payload_bytes.unique())
        los = sorted(real.sim_loss_pct.unique())
        s1, s2 = st.columns(2)
        pl = s1.select_slider("Message size for the loss charts", pls, value=1400 if 1400 in pls else pls[-1])
        lo = s2.select_slider("Packet loss for the size charts", los, value=los[min(1, len(los) - 1)],
                              format_func=lambda v: f"{v:g}%")
        by_loss = real[real.payload_bytes == pl]
        by_size = real[real.sim_loss_pct == lo]
        a, b = st.columns(2)
        with a:
            st.plotly_chart(viz.compare_chart(by_size, "payload_bytes", "throughput_mbps",
                            f"Throughput vs message size ({lo:g}% loss)", "Message size (bytes)", "Mbps"),
                            width="stretch", config=PLOT_CFG)
        with b:
            st.plotly_chart(viz.compare_chart(by_loss, "sim_loss_pct", "throughput_mbps",
                            f"Throughput vs loss ({pl} B messages)", "Packet loss (%)", "Mbps", log_y=True),
                            width="stretch", config=PLOT_CFG)
        a, b = st.columns(2)
        with a:
            st.plotly_chart(viz.compare_chart(by_loss, "sim_loss_pct", "avg_rtt_ms",
                            f"Round-trip time vs loss ({pl} B)", "Packet loss (%)", "ms"),
                            width="stretch", config=PLOT_CFG)
        with b:
            st.plotly_chart(viz.compare_chart(by_loss, "sim_loss_pct", "jitter_ms",
                            f"Jitter vs loss ({pl} B)", "Packet loss (%)", "ms"),
                            width="stretch", config=PLOT_CFG)

        st.subheader("Does the simulation match reality?")
        delay = float(real["delay_ms"].iloc[0]) if "delay_ms" in real else 5.0
        npk = int(real["packets_sent"].iloc[0]) if "packets_sent" in real else 2000
        base = cfg.with_(payload=int(pl), delay_ms=delay, packets=npk, bandwidth_mbps=0.0, udp_rate=4000.0,
                         max_window=64, min_rto_ms=20.0, seed=42, tcp_extra_rtt_ms=5.5)
        model = run_sweep(asdict(base), "loss_pct", tuple(float(v) for v in los)).drop(columns=["x"])
        st.plotly_chart(viz.measured_vs_model(by_loss, model, "sim_loss_pct", "throughput_mbps",
                        f"Measured (markers) vs model (dotted), {pl} B messages",
                        "Packet loss (%)", "Mbps"), width="stretch", config=PLOT_CFG)
        merged = by_loss.merge(model, on=["protocol", "sim_loss_pct"], suffixes=("_real", "_model"))
        if len(merged):
            err = ((merged.throughput_mbps_model / merged.throughput_mbps_real - 1).abs() * 100).median()
            same = int((merged.retransmissions_real.fillna(0) == merged.retransmissions_model).sum()) \
                if "retransmissions_real" in merged else None
            st.caption(f"Median throughput difference between model and measurement for this size: "
                       f"**{err:.1f}%**. The model uses the same random seed as the lab, so it loses the "
                       f"same packets" + (f" (retransmission counts match in {same} of {len(merged)} runs)."
                                          if same is not None else "."))
        with st.expander("Raw measurements"):
            st.dataframe(real, width="stretch")
            st.download_button("Download CSV", real.to_csv(index=False), "benchmark_results.csv", "text/csv")

# =========================================================================== #
# Tab 4 - how it works
# =========================================================================== #
with tab_how:
    l, r = st.columns(2)
    with l:
        st.subheader("The idea")
        st.markdown("""
The lab sends the **same stream of messages** over **TCP** and **UDP** under identical, repeatable
network conditions, and measures four things:

| Metric | Meaning |
|---|---|
| **Throughput** | delivered bytes × 8 ÷ transfer time |
| **RTT** | time from first send until the acknowledgment returns |
| **Jitter** | mean difference between consecutive RTTs |
| **Packet loss** | (sent − delivered) ÷ sent |

Both protocols use the same random seed per condition, so they face **exactly the same loss pattern**.
""")
        st.subheader("How loss and delay are emulated")
        st.markdown("""
Real loss is hard to reproduce, so the lab applies it in the application:

* **Delay:** each ack is held for 2 × delay before it returns.
* **UDP loss:** a lost datagram is never delivered and never recovered.
* **TCP loss:** the sender stalls for one recovery period, retransmits, and **halves its congestion
  window** (AIMD). Delivery stays at 100% while speed and latency suffer.
* **Rate:** UDP has no congestion control, so it is paced at a fixed rate; TCP's rate is set by its window.
* **Bottleneck (app only):** an optional finite link with a drop-tail queue, so you can watch congestion.
""")
    with r:
        st.subheader("Why TCP slows down under loss")
        st.markdown("""
1. A packet is lost. TCP notices only after about one RTT.
2. Everything behind it waits (**head-of-line blocking**), so the sender stalls.
3. TCP halves its window, so far fewer packets are in flight.
4. The window regrows slowly: +1 per RTT in congestion avoidance.

UDP does none of this. It keeps sending at a constant rate, so its speed barely changes, but every
lost packet is simply gone.
""")
        st.subheader("Message format")
        st.code("""header (23 bytes)  kind(B) test_id(I) seq(I) send_ts(d) delay_ms(H) msg_len(I)
ack    (33 bytes)  kind(B) test_id(I) seq(I) echoed_ts(d) rx_packets(Q) rx_bytes(Q)""", language="text")
        st.caption("The server echoes the client's timestamp, so RTT needs no clock synchronisation.")

    st.subheader("Run the real socket lab yourself")
    st.markdown("The app above uses a validated in-process model, so it works anywhere. "
                "To measure real sockets, run the original lab in two terminals:")
    st.code("python server.py --host 0.0.0.0 --tcp-port 5001 --udp-port 5002\n"
            "python client.py --host 127.0.0.1 --tcp-port 5001 --udp-port 5002", language="bash")
    st.markdown("Then upload `results/benchmark_results.csv` in the **Real lab results** tab.")
    st.caption("Prepared by Mohammed Reyadh · Department of Artificial Intelligence, "
               "College of Computer Science and Information Technology, University of Anbar.")
