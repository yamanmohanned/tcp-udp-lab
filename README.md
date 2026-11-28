# Practical TCP vs. UDP Performance Comparison Lab

An empirical lab that benchmarks **TCP** and **UDP** side by side under controlled
network conditions and measures **throughput, RTT/latency, jitter and packet loss**.

Prepared by **Mohammed Reyadh** — Department of Artificial Intelligence,
College of Computer Science and Information Technology, University of Anbar.

## Interactive web app (Streamlit)

`app.py` is a single-page interactive experiment titled **"What does reliability cost?"**.
Pick a network (or set loss, delay, message size and bottleneck bandwidth yourself) and the page shows:

1. **The experiment** — an animated stage where TCP and UDP carry the same traffic over the same
   network on one shared clock: the TCP handshake, data packets, acknowledgments, lost packets,
   retransmissions, loss-recovery stalls, the congestion window, and an optional bottleneck router.
   Every packet is one cell in a "packet fate" strip. Play, pause, change speed or scrub the timeline.
2. **The result** — a plain-language verdict and a side-by-side ledger of throughput, time to finish,
   round-trip time, jitter, data delivered and retransmissions.
3. **How the gap grows** — one interactive figure: choose a measure (throughput, round trip,
   delivered) and what to vary (loss, size, delay). The ringed points mark your current setting, and
   you can overlay the measurements from the real socket lab.

The app runs a deterministic **in-process model** of the lab (`simulator.py`), so it needs no sockets
and works on any host. The model uses the same random seed as `client.py`, so it loses exactly the same
packets as the real benchmark: loss and retransmission counts match in 32 of 32 measured conditions,
and the median throughput difference is about 2%.

Run it locally:

```bash
pip install -r requirements.txt
streamlit run app.py
```

### Deploy on Streamlit Community Cloud

1. Push this folder to a GitHub repository (keep `app.py`, `simulator.py`, `viz.py`,
   `requirements.txt`, `.streamlit/` and `results/benchmark_results.csv` in it).
2. Go to <https://share.streamlit.io>, sign in with GitHub and click **Create app**.
3. Choose the repository and branch, set **Main file path** to `app.py`, and click **Deploy**.

`requirements.txt` contains only what the app needs (Streamlit, Plotly, pandas).

## Project structure

| File | Purpose |
|---|---|
| `app.py` | **Streamlit web app** (entry point for deployment) |
| `simulator.py` | In-process model of the lab: same loss pattern, AIMD congestion control, optional bottleneck link |
| `viz.py` | The animated stage (canvas) and the Plotly trend figure |
| `protocol.py` | Shared message/ack format (header + padding, timestamp echo) |
| `server.py` | Listens on TCP and UDP at the same time, counts packets/bytes/sequence numbers, echoes acks |
| `client.py` | Runs the benchmark grid, prints summary tables, saves CSV + JSON |
| `plotter.py` | Builds the four comparison charts from the CSV |
| `build_presentation.py` | Generates the 10-slide `Project_Presentation.pptx` with the real charts and numbers |
| `results/` | Benchmark CSV/JSON, charts, and client/server logs |

## Setup

Python 3.9+ is required. The real socket lab (`server.py`, `client.py`) uses only the standard
library. The charts script and presentation builder need extra packages:

```bash
pip install -r requirements-lab.txt
```

## Running the real socket lab

**1. Start the server** (terminal 1):

```bash
python server.py --host 0.0.0.0 --tcp-port 5001 --udp-port 5002
```

**2. Run the benchmark** (terminal 2):

```bash
python client.py --host 127.0.0.1 --tcp-port 5001 --udp-port 5002
```

To test across two lab computers, run the server on one machine and pass its IP
address with `--host` on the other.

Useful client options:

| Option | Default | Meaning |
|---|---|---|
| `--payloads` | `64 512 1400 4096` | Message sizes in bytes |
| `--loss` | `0 2 5 10` | Simulated packet loss rates (%) |
| `--delay` | `5` | Added one-way delay in ms (RTT increases by 2 x delay) |
| `--packets` | `2000` | Messages per test |
| `--udp-rate` | `4000` | UDP sending rate in packets/s |
| `--max-window` | `64` | Maximum TCP congestion window (packets) |
| `--min-rto` | `20` | Minimum TCP loss-recovery time (ms) |
| `--seed` | `42` | Random seed, so loss patterns are repeatable |

Results are written to `results/benchmark_results.csv` and `results/benchmark_results.json`.

**3. Generate the charts:**

```bash
python plotter.py
```

Produces `throughput_vs_payload.png`, `throughput_vs_loss.png`,
`latency_jitter_comparison.png` and `packet_loss_comparison.png` in `results/`.

**4. Rebuild the presentation** (optional, uses the latest results):

```bash
python build_presentation.py
```

## How the impairments are emulated

Real loss and delay are hard to reproduce on localhost, so the lab emulates them
at the application level. This keeps every experiment repeatable on any machine.

- **Delay:** each message carries a delay value; the server holds its ack for
  2 x delay before sending it, without blocking the receive path.
- **UDP loss:** a "lost" datagram is never delivered and never recovered.
- **TCP loss:** the data still travels over a real kernel TCP connection. On a
  simulated loss the sender stalls for one recovery period (about one RTT, like
  fast retransmit), retransmits, and halves its congestion window. The window
  grows again with slow start and congestion avoidance (AIMD). Delivery stays at
  100 % while throughput and latency drop, which is how real TCP behaves.
- **Rate:** UDP has no congestion control, so it is sent at a fixed paced rate.
  TCP's rate is set by its congestion window.

Both protocols use the same random seed for each condition, so they face the
same loss pattern.

## Metrics

- **Throughput** = delivered bytes x 8 / transfer time (Mbps; also KB/s)
- **RTT** = time the ack arrives - time the message was first sent (the server
  echoes the client's timestamp, so no clock synchronisation is needed)
- **Jitter** = mean absolute difference between consecutive RTT samples
- **Packet loss** = (sent - delivered) / sent x 100, cross-checked against the
  server's own received-packet counter

## Inspecting the traffic in Wireshark

1. Open Wireshark and choose the capture interface:
   - Same machine: the loopback interface (`lo` on Linux, `Loopback: lo0` on macOS,
     `Adapter for loopback traffic capture` / Npcap Loopback on Windows).
   - Two machines: the Ethernet/Wi-Fi interface connected to the lab network.
2. Start the capture, then run a short test, for example:
   ```bash
   python client.py --payloads 1400 --loss 0 5 --packets 200
   ```
3. Stop the capture and apply these display filters:

| Filter | What to look for |
|---|---|
| `tcp.port == 5001` | All TCP benchmark traffic |
| `tcp.port == 5001 && tcp.flags.syn == 1` | The 3-way handshake: SYN, then SYN-ACK |
| `tcp.port == 5001 && tcp.len == 0` | Pure ACK segments |
| `tcp.analysis.retransmission` | Kernel-level retransmissions (rare on loopback) |
| `tcp.analysis.flags` | Duplicate ACKs, window problems, etc. |
| `tcp.port == 5001 && tcp.flags.fin == 1` | Connection teardown |
| `udp.port == 5002` | All UDP datagrams; note there is no handshake and no transport-level ACK |

What to verify:

- **3-way handshake:** SYN -> SYN-ACK -> ACK appears before any TCP data; UDP
  sends data in its very first packet.
- **ACKs and sequence numbers:** right-click a TCP packet > *Follow > TCP Stream*,
  or use *Statistics > Flow Graph* to see sequence/ACK numbers advance.
- **Header overhead:** expand a packet: the TCP header is 20+ bytes (32 with
  timestamps option), the UDP header is always 8 bytes.
- **Retransmissions:** because loss is emulated in the application, retransmitted
  messages appear as normal data segments after a short pause. To see real kernel
  retransmissions, add real loss on Linux with
  `sudo tc qdisc add dev lo root netem loss 5%` (remove it with
  `sudo tc qdisc del dev lo root`) and filter on `tcp.analysis.retransmission`.
- **Volume comparison:** *Statistics > Conversations* and *Statistics > I/O Graphs*.

## Notes and limitations

- Absolute numbers depend on the CPU and Python speed; the comparison between
  the protocols is what matters.
- The TCP congestion behaviour is a simplified AIMD model on top of real TCP,
  chosen to make the effect of loss visible and repeatable.
