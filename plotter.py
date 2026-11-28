"""Generate publication-style comparison charts from results/benchmark_results.csv.

Usage:
    python plotter.py [--csv results/benchmark_results.csv] [--out results]
"""

import argparse
import csv
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = {"TCP": "#1f4e79", "UDP": "#e07a1f"}
REFERENCE_PAYLOAD = 1400   # payload used for the loss / latency experiments

plt.rcParams.update({
    "figure.dpi": 100, "savefig.dpi": 300, "font.size": 11,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.3, "axes.axisbelow": True,
    "legend.frameon": False,
})


def load(csv_path):
    with open(csv_path) as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            if k != "protocol" and v != "":
                r[k] = float(v)
    return rows


def series(rows, proto, x_key, y_key, **filters):
    pts = sorted((r[x_key], r[y_key]) for r in rows if r["protocol"] == proto
                 and all(r[k] == v for k, v in filters.items()))
    return [p[0] for p in pts], [p[1] for p in pts]


def grouped_bars(ax, rows, x_key, y_key, fmt="{:.1f}", **filters):
    """Side-by-side TCP/UDP bars on categorical x positions, with value labels."""
    width = 0.38
    for i, proto in enumerate(("TCP", "UDP")):
        xs, ys = series(rows, proto, x_key, y_key, **filters)
        pos = [j + (i - 0.5) * width for j in range(len(xs))]
        bars = ax.bar(pos, ys, width, label=proto, color=COLORS[proto])
        ax.bar_label(bars, labels=[fmt.format(y) for y in ys], padding=2, fontsize=8.5)
    ax.set_xticks(range(len(xs)))
    ax.set_ylim(0, ax.get_ylim()[1] * 1.22)        # headroom for labels + legend
    return xs


def throughput_vs_payload(rows, out):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    xs = grouped_bars(ax, rows, "payload_bytes", "throughput_mbps", sim_loss_pct=0)
    ax.set_xticklabels([f"{int(x)} B" for x in xs])
    ax.set_xlabel("Payload size (bytes per message)")
    ax.set_ylabel("Throughput (Mbps)")
    ax.set_title("Throughput vs. Payload Size (0% simulated loss)", fontweight="bold")
    ax.legend(loc="upper left", ncol=2)
    save(fig, out, "throughput_vs_payload.png")


def throughput_vs_loss(rows, out):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    for proto in ("TCP", "UDP"):
        xs, ys = series(rows, proto, "sim_loss_pct", "throughput_mbps",
                        payload_bytes=REFERENCE_PAYLOAD)
        ax.plot(xs, ys, marker="o", lw=2.2, ms=7, color=COLORS[proto], label=proto)
        for x, y in zip(xs, ys):
            ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 8),
                        ha="center", fontsize=9, color=COLORS[proto])
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{int(x)}%" for x in xs])
    ax.set_xlabel("Simulated packet loss rate")
    ax.set_ylabel("Throughput (Mbps)")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
    ax.set_title(f"Impact of Packet Loss on Throughput ({REFERENCE_PAYLOAD} B payload)",
                 fontweight="bold")
    ax.legend(loc="upper right", ncol=2)
    save(fig, out, "throughput_vs_loss.png")


def latency_jitter(rows, out):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, key, label, fmt in ((ax1, "avg_rtt_ms", "Average RTT (ms)", "{:.1f}"),
                                (ax2, "jitter_ms", "Jitter (ms)", "{:.2f}")):
        xs = grouped_bars(ax, rows, "sim_loss_pct", key, fmt=fmt,
                          payload_bytes=REFERENCE_PAYLOAD)
        ax.set_xticklabels([f"{int(x)}%" for x in xs])
        ax.set_xlabel("Simulated packet loss rate")
        ax.set_ylabel(label)
        ax.legend(loc="upper left", ncol=2)
    ax1.set_title("Average Latency (RTT)", fontweight="bold")
    ax2.set_title("Jitter (RTT variation)", fontweight="bold")
    fig.suptitle(f"Latency & Jitter vs. Packet Loss ({REFERENCE_PAYLOAD} B payload)",
                 fontweight="bold", fontsize=13)
    save(fig, out, "latency_jitter_comparison.png")


def packet_loss(rows, out):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    xs = grouped_bars(ax, rows, "sim_loss_pct", "packet_loss_pct", fmt="{:.2f}%",
                      payload_bytes=REFERENCE_PAYLOAD)
    ax.set_xticklabels([f"{int(x)}%" for x in xs])
    _, retx = series(rows, "TCP", "sim_loss_pct", "retransmissions",
                     payload_bytes=REFERENCE_PAYLOAD)
    _, sent = series(rows, "TCP", "sim_loss_pct", "packets_sent",
                     payload_bytes=REFERENCE_PAYLOAD)
    rates = [100 * r / s for r, s in zip(retx, sent)]
    ax.plot([j - 0.19 for j in range(len(xs))], rates, ":D", color="#555555",
            ms=6, label="TCP retransmission rate (hidden from the app)")
    ax.set_xlabel("Simulated packet loss rate")
    ax.set_ylabel("Application-level packet loss (%)")
    ax.set_ylim(bottom=0)
    ax.set_title("Delivered Packet Loss: TCP recovers, UDP does not", fontweight="bold")
    ax.legend(loc="upper left", ncol=2)
    save(fig, out, "packet_loss_comparison.png")


def save(fig, out, name):
    fig.tight_layout()
    path = os.path.join(out, name)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {path}")


def main():
    p = argparse.ArgumentParser(description="Plot TCP vs UDP benchmark results")
    p.add_argument("--csv", default="results/benchmark_results.csv")
    p.add_argument("--out", default="results")
    args = p.parse_args()
    rows = load(args.csv)
    os.makedirs(args.out, exist_ok=True)
    throughput_vs_payload(rows, args.out)
    throughput_vs_loss(rows, args.out)
    latency_jitter(rows, args.out)
    packet_loss(rows, args.out)


if __name__ == "__main__":
    main()
