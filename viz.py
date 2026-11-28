"""Interactive visuals: Plotly figures and the animated packet-flow canvas."""

from __future__ import annotations

import json

import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Categorical slots 1 and 2 of the validated palette; TCP is always blue and UDP
# always orange, in every chart, so colour follows the protocol, never its rank.
COLORS = {"TCP": "#2a78d6", "UDP": "#eb6834"}
DASH = {"TCP": "solid", "UDP": "dash"}                 # secondary (non-colour) encoding
SYMBOL = {"TCP": "circle", "UDP": "square"}
CRITICAL = "#d03b3b"
MUTED = "#898781"

_BASE = dict(
    margin=dict(l=10, r=10, t=44, b=10),
    hovermode="x unified",
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    font=dict(size=13),
)


def _style(fig, title, xtitle, ytitle, height=340):
    fig.update_layout(title=dict(text=title, font=dict(size=15)), height=height, **_BASE)
    fig.update_xaxes(title_text=xtitle, showgrid=False, zeroline=False)
    fig.update_yaxes(title_text=ytitle, gridcolor="rgba(137,135,129,0.22)", zeroline=False,
                     rangemode="tozero")
    return fig


def _line(df, proto, x, y, **kw):
    d = df[df["protocol"] == proto]
    return go.Scatter(
        x=d[x], y=d[y], name=proto, mode="lines+markers",
        line=dict(color=COLORS[proto], width=2.5, dash=DASH[proto]),
        marker=dict(color=COLORS[proto], size=8, symbol=SYMBOL[proto],
                    line=dict(width=2, color="rgba(255,255,255,0.9)")),
        **kw)


# --------------------------------------------------------------------------- #
# Comparison charts over a sweep / measured grid
# --------------------------------------------------------------------------- #
def compare_chart(df, x, y, title, xtitle, ytitle, log_y=False, height=340):
    fig = go.Figure()
    for proto in ("TCP", "UDP"):
        fig.add_trace(_line(df, proto, x, y, hovertemplate=f"{proto}: %{{y:,.2f}}<extra></extra>"))
    _style(fig, title, xtitle, ytitle, height)
    if log_y:
        fig.update_yaxes(type="log", rangemode="normal")
    return fig


def ratio_heatmap(grid, losses, payloads):
    """TCP throughput as a % of UDP throughput over loss x payload."""
    z = [[grid[(pl, lo)] for lo in losses] for pl in payloads]
    fig = go.Figure(go.Heatmap(
        z=z, x=[f"{lo:g}%" for lo in losses], y=[f"{pl} B" for pl in payloads],
        colorscale=[[0, "#cde2fb"], [0.5, "#5598e7"], [1, "#0d366b"]], zmin=0, zmax=100,
        text=[[f"{v:.0f}%" for v in row] for row in z], texttemplate="%{text}",
        hovertemplate="loss %{x}, payload %{y}<br>TCP gets %{z:.1f}% of UDP's throughput<extra></extra>",
        colorbar=dict(title="TCP / UDP", ticksuffix="%")))
    fig.update_layout(title=dict(text="How much of UDP's speed does TCP keep?", font=dict(size=15)),
                      height=340, margin=dict(l=10, r=10, t=44, b=10),
                      xaxis_title="Simulated packet loss", yaxis_title="Payload")
    return fig


# --------------------------------------------------------------------------- #
# Single-run charts
# --------------------------------------------------------------------------- #
def rtt_timeline(tcp, udp):
    fig = go.Figure()
    for run in (tcp, udp):
        pk = [p for p in run.packets if p["rtt"] is not None]
        fig.add_trace(go.Scattergl(
            x=[p["seq"] for p in pk], y=[p["rtt"] * 1000 for p in pk], name=run.proto,
            mode="lines+markers" if len(pk) < 400 else "lines",
            line=dict(color=COLORS[run.proto], width=1.6, dash=DASH[run.proto]),
            marker=dict(size=5, color=COLORS[run.proto], symbol=SYMBOL[run.proto]),
            hovertemplate=run.proto + " packet %{x}: %{y:.1f} ms<extra></extra>"))
    return _style(fig, "Round-trip time of every packet", "Packet number", "RTT (ms)")


def cwnd_chart(tcp):
    tr = tcp.cwnd_trace
    t = [x[0] * 1000 for x in tr]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t, y=[x[2] for x in tr], name="ssthresh", mode="lines",
                             line=dict(color=MUTED, width=1.5, dash="dot"),
                             hovertemplate="ssthresh %{y:.1f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=t, y=[x[1] for x in tr], name="cwnd", mode="lines",
                             line=dict(color=COLORS["TCP"], width=2.2, shape="hv"),
                             fill="tozeroy", fillcolor="rgba(42,120,214,0.12)",
                             hovertemplate="cwnd %{y:.1f} packets<extra></extra>"))
    for a, b in tcp.stalls[:200]:
        fig.add_vrect(x0=a * 1000, x1=b * 1000, fillcolor=CRITICAL, opacity=0.10, line_width=0)
    fig.update_layout(showlegend=True)
    return _style(fig, "TCP congestion window (red bands = loss-recovery stalls)",
                  "Time (ms)", "Window (packets)")


def goodput_chart(tcp, udp, bins=60):
    fig = go.Figure()
    end = max(max((p["ack"] or 0) for p in r.packets) for r in (tcp, udp))
    width = end / bins
    for run in (tcp, udp):
        counts = [0] * bins
        for p in run.packets:
            if p["ack"] is not None:
                counts[min(int(p["ack"] / width), bins - 1)] += 1
        mbps = [c * run.cfg.payload * 8 / width / 1e6 for c in counts]
        fig.add_trace(go.Scatter(
            x=[(i + 0.5) * width * 1000 for i in range(bins)], y=mbps, name=run.proto,
            mode="lines", line=dict(color=COLORS[run.proto], width=2.2, dash=DASH[run.proto],
                                    shape="spline", smoothing=0.4),
            hovertemplate=run.proto + ": %{y:.1f} Mbps<extra></extra>"))
    return _style(fig, "Delivered throughput over time", "Time (ms)", "Mbps")


def measured_vs_model(real_df, sim_df, x, y, title, xtitle, ytitle):
    fig = go.Figure()
    for proto in ("TCP", "UDP"):
        r = real_df[real_df["protocol"] == proto]
        s = sim_df[sim_df["protocol"] == proto]
        fig.add_trace(go.Scatter(
            x=r[x], y=r[y], name=f"{proto} measured", mode="markers",
            marker=dict(color=COLORS[proto], size=11, symbol=SYMBOL[proto],
                        line=dict(width=2, color="rgba(255,255,255,0.9)")),
            hovertemplate=f"{proto} measured: %{{y:,.2f}}<extra></extra>"))
        fig.add_trace(go.Scatter(
            x=s[x], y=s[y], name=f"{proto} model", mode="lines",
            line=dict(color=COLORS[proto], width=2, dash="dot"),
            hovertemplate=f"{proto} model: %{{y:,.2f}}<extra></extra>"))
    return _style(fig, title, xtitle, ytitle)


# --------------------------------------------------------------------------- #
# Animated packet-flow canvas (self-contained HTML, rendered in an iframe)
# --------------------------------------------------------------------------- #
def animation_html(payload: dict, dark: bool = False, height: int = 560) -> str:
    theme = {
        "bg": "#1a1a19" if dark else "#fcfcfb",
        "ink": "#f0efec" if dark else "#0b0b0b",
        "ink2": "#c3c2b7" if dark else "#52514e",
        "muted": "#898781",
        "line": "#383835" if dark else "#e1e0d9",
        "box": "#262624" if dark else "#f1f0ec",
        "tcp": "#3987e5" if dark else COLORS["TCP"],
        "udp": "#e8744a" if dark else COLORS["UDP"],
        "bad": "#ec5a5a" if dark else CRITICAL,
    }
    return (_ANIM_HTML.replace("__DATA__", json.dumps(payload, separators=(",", ":")))
            .replace("__THEME__", json.dumps(theme))
            .replace("__HEIGHT__", str(height)))


_ANIM_HTML = r"""
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  :root{color-scheme:light dark}
  *{box-sizing:border-box}
  html,body{margin:0;background:transparent;font-family:"Source Sans Pro",system-ui,-apple-system,Segoe UI,sans-serif}
  #wrap{border:1px solid var(--line);border-radius:12px;background:var(--bg);overflow:hidden}
  canvas{display:block;width:100%}
  #bar{display:flex;gap:10px;align-items:center;padding:10px 14px;border-top:1px solid var(--line);
       color:var(--ink2);font-size:13px;flex-wrap:wrap}
  button,select{font:inherit;color:var(--ink);background:var(--box);border:1px solid var(--line);
       border-radius:8px;padding:6px 12px;cursor:pointer}
  button:hover,select:hover{border-color:var(--muted)}
  button.primary{background:var(--tcp);border-color:var(--tcp);color:#fff;min-width:84px}
  input[type=range]{flex:1;min-width:140px;accent-color:var(--tcp)}
  #clock{font-variant-numeric:tabular-nums;min-width:112px;text-align:right;color:var(--ink)}
  #legend{display:flex;gap:16px;flex-wrap:wrap;padding:0 14px 12px;color:var(--ink2);font-size:12.5px}
  #legend span{display:inline-flex;align-items:center;gap:6px}
</style></head>
<body>
<div id="wrap">
  <canvas id="cv"></canvas>
  <div id="bar">
    <button id="play" class="primary" aria-label="Play or pause">Pause</button>
    <button id="restart" aria-label="Restart">Restart</button>
    <label>Speed <select id="speed">
      <option value="0.25">0.25×</option><option value="0.5">0.5×</option>
      <option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option>
    </select></label>
    <input id="scrub" type="range" min="0" max="1000" value="0" aria-label="Timeline">
    <span id="clock">t = 0.0 ms</span>
  </div>
  <div id="legend"></div>
</div>
<script>
const D = __DATA__, C = __THEME__;
const root = document.documentElement;
for (const k in C) root.style.setProperty('--' + k, C[k]);

const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const H = __HEIGHT__ - 118;               // canvas height (controls take the rest)
const PLAY_SECONDS = 14;                  // wall-clock length at 1x
let W = 800, dpr = 1;
function resize(){
  dpr = window.devicePixelRatio || 1;
  W = Math.max(320, document.getElementById('wrap').clientWidth);
  cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + 'px';
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  draw();
}
window.addEventListener('resize', resize);

const END = D.end, d = D.d;
let T = 0, playing = true, speed = 1, last = null;
const font = (s, w) => `${w || 400} ${s}px "Source Sans Pro",system-ui,sans-serif`;

// ---- geometry -----------------------------------------------------------
function layout(){
  const m = W < 560 ? 70 : 96;
  return {xc: m, xs: W - m, bw: W < 560 ? 54 : 70};
}
const dropFrac = (seq, queue) => queue ? 0.5 : 0.3 + 0.4 * ((seq * 2654435761 % 1000) / 1000);

// ---- primitives ---------------------------------------------------------
function rr(x, y, w, h, r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();}
function dot(x, y, r, col){ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();}
function ring(x, y, r, col){ctx.strokeStyle = col; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.stroke();}
function diamond(x, y, r, col){ctx.fillStyle = col; ctx.beginPath(); ctx.moveTo(x, y-r); ctx.lineTo(x+r, y); ctx.lineTo(x, y+r); ctx.lineTo(x-r, y); ctx.closePath(); ctx.fill();}
function cross(x, y, r, a){ctx.globalAlpha = a; ctx.strokeStyle = C.bad; ctx.lineWidth = 2.4; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(x-r, y-r); ctx.lineTo(x+r, y+r); ctx.moveTo(x+r, y-r); ctx.lineTo(x-r, y+r); ctx.stroke(); ctx.globalAlpha = 1;}
function text(s, x, y, size, col, align, w){ctx.font = font(size, w); ctx.fillStyle = col; ctx.textAlign = align || 'left'; ctx.textBaseline = 'middle'; ctx.fillText(s, x, y);}
function chip(s, x, y, col){
  ctx.font = font(12, 600); const w = ctx.measureText(s).width + 16;
  ctx.fillStyle = col; ctx.globalAlpha = .14; rr(x, y - 11, w, 22, 11); ctx.fill(); ctx.globalAlpha = 1;
  ctx.strokeStyle = col; ctx.lineWidth = 1; rr(x, y - 11, w, 22, 11); ctx.stroke();
  text(s, x + 8, y + .5, 12, col, 'left', 600);
}

// ---- one protocol panel -------------------------------------------------
function panel(P, name, col, y0, h, isTcp){
  const L = layout(), xc = L.xc, xs = L.xs, x1 = xc + L.bw/2 + 6, x2 = xs - L.bw/2 - 6, len = x2 - x1;
  const midY = y0 + (isTcp ? 92 : 78), yf = midY - 11, yb = midY + 11;
  const off = isTcp ? D.off : 0;

  // title + state chip
  text(name, 16, y0 + 18, 15, C.ink, 'left', 700);
  text(isTcp ? 'reliable · ordered · congestion-controlled' : 'fire-and-forget · no recovery · paced',
       16 + ctx.measureText(name).width + 14, y0 + 19, 12.5, C.muted);
  const done = T >= P.end, fin = '✓ finished in ' + (P.end * 1000).toFixed(0) + ' ms';
  if (done) chip(fin, W - (W < 560 ? 168 : 176), y0 + 18, col);
  else if (isTcp) T < off ? chip('3-way handshake…', W - 150, y0 + 18, col) : chip('ESTABLISHED', W - 118, y0 + 18, col);
  else chip('no handshake — sending', W - 164, y0 + 18, col);

  // lanes + endpoints
  ctx.strokeStyle = C.line; ctx.lineWidth = 1.4; ctx.setLineDash([2, 5]);
  for (const y of [yf, yb]){ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(x2, y); ctx.stroke();}
  ctx.setLineDash([]);
  if (D.bandwidth > 0){            // bottleneck marker mid-path
    const bx = x1 + len/2; ctx.fillStyle = C.box; ctx.strokeStyle = C.muted; ctx.lineWidth = 1;
    rr(bx - 7, midY - 26, 14, 52, 5); ctx.fill(); ctx.stroke();
    text(D.bandwidth + ' Mbps', bx, midY - 36, 11, C.muted, 'center');
  }
  for (const [x, lab] of [[xc, 'Client'], [xs, 'Server']]){
    ctx.fillStyle = C.box; ctx.strokeStyle = C.line; ctx.lineWidth = 1.4;
    rr(x - L.bw/2, midY - 26, L.bw, 52, 10); ctx.fill(); ctx.stroke();
    text(lab, x, midY, 12.5, C.ink2, 'center', 600);
  }

  // handshake packets (TCP only)
  if (isTcp){
    const hs = [[0, d, 'f', 'SYN'], [d, 2*d, 'b', 'SYN-ACK'], [2*d, 3*d, 'f', 'ACK']];
    for (const [a, b, dir, lab] of hs){
      if (T < a || T > b) continue;
      const f = (T - a) / (b - a), x = dir === 'f' ? x1 + f*len : x2 - f*len, y = dir === 'f' ? yf : yb;
      ctx.fillStyle = C.tcp; rr(x - 5, y - 5, 10, 10, 3); ctx.fill();
      text(lab, x, y + (dir === 'f' ? -15 : 17), 11.5, C.ink2, 'center', 600);
    }
  }

  // packets
  let sent = 0, arrived = 0, acked = 0, lossEv = 0, inflight = 0;
  const xdur = END * 0.035;
  for (const [seq, sends, arr, ack] of P.pk){
    const t0 = sends[0][0];
    if (t0 <= T) sent++;
    if (arr !== null && arr <= T) arrived++;
    if (ack !== null && ack <= T) acked++;
    sends.forEach(([ts, dr, q], i) => {
      const retx = i > 0;
      if (dr){                                     // lost on the way
        const f = dropFrac(seq, q), tdie = ts + d * f;
        if (tdie <= T) lossEv++;
        if (T >= ts && T < tdie){
          const x = x1 + len * f * ((T - ts) / (tdie - ts));
          retx ? diamond(x, yf, 4.5, col) : dot(x, yf, 4, col);
        } else if (T >= tdie && T < tdie + xdur){
          cross(x1 + len * f, yf, 5.5, 1 - (T - tdie) / xdur);
        }
      } else if (arr !== null && T >= ts && T <= arr){   // delivered flight
        const x = x1 + len * ((T - ts) / Math.max(arr - ts, 1e-9));
        retx ? diamond(x, yf, 4.8, col) : dot(x, yf, 4, col);
      }
    });
    if (arr !== null && ack !== null && T > arr && T <= ack){   // ack flight, server -> client
      const x = x2 - len * ((T - arr) / Math.max(ack - arr, 1e-9));
      ring(x, yb, 3.4, col);
    }
  }
  inflight = sent - acked - (isTcp ? lossEv * 0 : 0);

  // counters
  const cy = midY + 52;
  const items = isTcp
    ? [['Sent', sent], ['Arrived', arrived], ['ACKed', acked], ['Loss events (retransmitted)', lossEv]]
    : [['Sent', sent], ['Arrived', arrived], ['Lost (gone forever)', lossEv]];
  let cx = 16;
  for (const [k, v] of items){
    ctx.font = font(12.5, 400); const kw = ctx.measureText(k + ' ').width;
    text(k, cx, cy, 12.5, C.muted); text(String(v), cx + kw, cy, 13, k.startsWith('Loss') || k.startsWith('Lost') ? C.bad : C.ink, 'left', 700);
    ctx.font = font(13, 700); cx += kw + ctx.measureText(String(v)).width + 22;
  }

  if (isTcp){
    // stall banner
    const stalled = P.stalls.some(([a, b]) => T >= a && T < b);
    if (stalled) chip('sender stalled — recovering a lost packet', xc + L.bw/2 + 6, y0 + 40, C.bad);
    // cwnd sparkline
    const sy0 = cy + 34, sh = 46, sx0 = 16, sx1 = W - 16;
    text('Congestion window', sx0, sy0 - 4, 11.5, C.muted);
    ctx.strokeStyle = C.line; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(sx0, sy0 + sh); ctx.lineTo(sx1, sy0 + sh); ctx.stroke();
    for (const [a, b] of P.stalls){ if (a > T) break;
      ctx.fillStyle = C.bad; ctx.globalAlpha = .13;
      const xa = sx0 + (sx1 - sx0) * a / END, xb = sx0 + (sx1 - sx0) * Math.min(b, T) / END;
      ctx.fillRect(xa, sy0, Math.max(xb - xa, 1), sh); ctx.globalAlpha = 1; }
    ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.beginPath();
    let started = false, cur = 10, prev = null;
    for (const [t, c] of P.cwnd){
      if (t > T) break; cur = c;
      const x = sx0 + (sx1 - sx0) * t / END, y = sy0 + sh - sh * Math.min(c / D.maxw, 1);
      if (!started){ctx.moveTo(x, y); started = true;} else { ctx.lineTo(x, prev); ctx.lineTo(x, y); }
      prev = y;
    }
    ctx.stroke();
    text('cwnd ' + cur.toFixed(1) + ' / ' + D.maxw, sx1, sy0 - 4, 12, C.ink, 'right', 700);
    const cxp = sx0 + (sx1 - sx0) * Math.min(T / END, 1);
    ctx.strokeStyle = C.muted; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(cxp, sy0); ctx.lineTo(cxp, sy0 + sh); ctx.stroke();
  }
}

function draw(){
  ctx.clearRect(0, 0, W, H);
  const tcpH = 236;
  panel(D.tcp, 'TCP', C.tcp, 4, tcpH, true);
  ctx.strokeStyle = C.line; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(0, tcpH + 10); ctx.lineTo(W, tcpH + 10); ctx.stroke();
  panel(D.udp, 'UDP', C.udp, tcpH + 14, H - tcpH - 14, false);
  document.getElementById('clock').textContent = 't = ' + (T * 1000).toFixed(1) + ' ms';
  document.getElementById('scrub').value = Math.round(1000 * T / END);
}

// ---- playback -----------------------------------------------------------
function frame(now){
  if (last === null) last = now;
  const dt = (now - last) / 1000; last = now;
  if (playing){
    T += dt * speed * END / PLAY_SECONDS;
    if (T >= END){ T = END; playing = false; btn.textContent = 'Replay'; }
    draw();
  }
  requestAnimationFrame(frame);
}
const btn = document.getElementById('play');
btn.onclick = () => {
  if (T >= END){ T = 0; playing = true; btn.textContent = 'Pause'; }
  else { playing = !playing; btn.textContent = playing ? 'Pause' : 'Play'; }
  draw();
};
document.getElementById('restart').onclick = () => { T = 0; playing = true; btn.textContent = 'Pause'; draw(); };
document.getElementById('speed').onchange = e => speed = parseFloat(e.target.value);
document.getElementById('scrub').oninput = e => { T = END * e.target.value / 1000; playing = false; btn.textContent = 'Play'; draw(); };

document.getElementById('legend').innerHTML = [
  `<span><svg width="14" height="14"><circle cx="7" cy="7" r="4.5" fill="${C.ink2}"/></svg>data packet</span>`,
  `<span><svg width="14" height="14"><circle cx="7" cy="7" r="4" fill="none" stroke="${C.ink2}" stroke-width="1.6"/></svg>acknowledgment (back to client)</span>`,
  `<span><svg width="14" height="14"><path d="M7 2 12 7 7 12 2 7Z" fill="${C.ink2}"/></svg>TCP retransmission</span>`,
  `<span><svg width="14" height="14"><path d="M2 2 12 12M12 2 2 12" stroke="${C.bad}" stroke-width="2.4" stroke-linecap="round"/></svg>packet lost</span>`,
  `<span><svg width="14" height="14"><rect x="2" y="2" width="10" height="10" rx="3" fill="${C.tcp}"/></svg>handshake</span>`
].join('');
resize();
requestAnimationFrame(frame);
</script></body></html>
"""
