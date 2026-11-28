"""Visuals: the animated experiment stage and the trend figure."""

from __future__ import annotations

import json

import plotly.graph_objects as go

# TCP is always blue and UDP always orange (categorical slots 1 and 2 of a validated
# palette), in every figure. Colour follows the protocol, never its rank. Line dash and
# marker shape repeat the encoding so identity never relies on colour alone.
COLORS = {"TCP": "#3987e5", "UDP": "#eb6834"}
DASH = {"TCP": "solid", "UDP": "dash"}
SYMBOL = {"TCP": "circle", "UDP": "square"}
MUTED = "#8a8a94"
FONT = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif"


# --------------------------------------------------------------------------- #
# Trend figure
# --------------------------------------------------------------------------- #
def trend_chart(df, x, y, *, xtitle, ytitle, unit, current, xsuffix="", decimals=1,
                log=False, real=None, height=400):
    """TCP and UDP against one swept variable, with a marker at the user's setting."""
    fig = go.Figure()
    for proto in ("TCP", "UDP"):
        col = COLORS[proto]
        d = df[df["protocol"] == proto].sort_values(x)
        fig.add_trace(go.Scatter(
            x=d[x], y=d[y], name=proto, mode="lines+markers",
            line=dict(color=col, width=3, dash=DASH[proto]),
            marker=dict(color=col, size=7, symbol=SYMBOL[proto]),
            hovertemplate=f"<b>{proto}</b>  %{{y:,.{decimals}f}} {unit}<extra></extra>"))
        here = d[d[x] == current]
        fig.add_trace(go.Scatter(                       # "you are here" ring
            x=here[x], y=here[y], mode="markers", showlegend=False, hoverinfo="skip",
            marker=dict(color=col, size=15, symbol=SYMBOL[proto],
                        line=dict(color="rgba(255,255,255,0.95)", width=3))))
        last = d.iloc[-1]                               # direct label at the line end
        fig.add_trace(go.Scatter(
            x=[last[x]], y=[last[y]], mode="text", text=[f"  {proto}"], textposition="middle right",
            textfont=dict(color=col, size=13, family=FONT), showlegend=False, hoverinfo="skip",
            cliponaxis=False))
        if real is not None and len(real):
            r = real[real["protocol"] == proto]
            fig.add_trace(go.Scatter(
                x=r[x], y=r[y], name=f"{proto} measured on real sockets", mode="markers",
                marker=dict(symbol="diamond-open", size=12, color=col, line=dict(width=2.5, color=col)),
                hovertemplate=f"<b>{proto} measured</b>  %{{y:,.{decimals}f}} {unit}<extra></extra>"))
    fig.add_vline(x=current, line=dict(color=MUTED, width=1, dash="dot"))
    fig.add_annotation(x=current, y=1, yref="paper", yanchor="bottom", showarrow=False,
                       text="your setting", font=dict(size=11, color=MUTED, family=FONT))
    fig.update_layout(
        height=height, margin=dict(l=4, r=64, t=28, b=8), hovermode="x unified",
        font=dict(family=FONT, size=13), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="top", y=-0.2, x=0, font=dict(size=12)),
        hoverlabel=dict(font=dict(family=FONT, size=13)))
    fig.update_xaxes(title=dict(text=xtitle, font=dict(size=12, color=MUTED)), showgrid=False,
                     zeroline=False, ticksuffix=xsuffix, tickvals=sorted(df[x].unique()),
                     showline=True, linecolor="rgba(138,138,148,0.35)")
    fig.update_yaxes(title=dict(text=ytitle, font=dict(size=12, color=MUTED)),
                     gridcolor="rgba(138,138,148,0.18)", zeroline=False)
    if log:
        fig.update_yaxes(type="log")
    else:
        fig.update_yaxes(rangemode="tozero")
    return fig


# --------------------------------------------------------------------------- #
# The stage: packets crossing the network, both protocols on one clock
# --------------------------------------------------------------------------- #
def animation_html(payload: dict, height: int = 590) -> str:
    return (_STAGE.replace("__DATA__", json.dumps(payload, separators=(",", ":")))
            .replace("__HEIGHT__", str(height)))


_STAGE = r"""
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500&display=swap');
  :root{--bg:#0a0f1c;--panel:#0f172a;--line:#1c2742;--ink:#e8eefc;--muted:#8693b0;--tcp:#5aa2ff;--udp:#ff9158}
  *{box-sizing:border-box}
  html,body{margin:0;background:transparent;font-family:Inter,system-ui,-apple-system,Segoe UI,sans-serif}
  #stage{background:var(--bg);border-radius:18px;overflow:hidden;box-shadow:0 1px 0 rgba(255,255,255,.04) inset}
  canvas{display:block;width:100%}
  #bar{display:flex;gap:14px;align-items:center;padding:12px 18px 10px;color:var(--muted);font-size:12.5px}
  .ico{width:38px;height:38px;border-radius:50%;border:1px solid var(--line);background:#121b30;color:var(--ink);
       display:grid;place-items:center;cursor:pointer;padding:0;flex:none;transition:background .15s,border-color .15s}
  .ico:hover{background:#18243f;border-color:#2b3b61}
  .ico.main{background:var(--tcp);border-color:var(--tcp);color:#06101f}
  .ico.main:hover{filter:brightness(1.08)}
  .seg{display:flex;background:#121b30;border:1px solid var(--line);border-radius:999px;padding:2px;flex:none}
  .seg button{font:inherit;font-weight:600;color:var(--muted);background:none;border:0;border-radius:999px;padding:5px 11px;cursor:pointer}
  .seg button.on{background:#223054;color:var(--ink)}
  input[type=range]{-webkit-appearance:none;appearance:none;flex:1;min-width:110px;height:22px;background:transparent;cursor:pointer;margin:0}
  input[type=range]::-webkit-slider-runnable-track{height:4px;border-radius:4px;background:linear-gradient(to right,var(--tcp) var(--p,0%),#1c2742 var(--p,0%))}
  input[type=range]::-moz-range-track{height:4px;border-radius:4px;background:#1c2742}
  input[type=range]::-moz-range-progress{height:4px;border-radius:4px;background:var(--tcp)}
  input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:14px;height:14px;border-radius:50%;background:#fff;margin-top:-5px;box-shadow:0 0 0 4px rgba(90,162,255,.25)}
  input[type=range]::-moz-range-thumb{width:14px;height:14px;border:0;border-radius:50%;background:#fff;box-shadow:0 0 0 4px rgba(90,162,255,.25)}
  #clock{font-family:'JetBrains Mono',ui-monospace,monospace;font-weight:500;color:var(--ink);min-width:92px;text-align:right;flex:none}
  #key{display:flex;gap:18px;flex-wrap:wrap;padding:0 18px 16px;color:var(--muted);font-size:12px}
  #key span{display:inline-flex;align-items:center;gap:7px}
  @media(max-width:560px){#bar{flex-wrap:wrap;row-gap:8px}#bar input{order:9;flex:1 1 calc(100% - 112px)}#clock{order:10;min-width:90px}}
</style></head>
<body>
<div id="stage">
  <canvas id="cv"></canvas>
  <div id="bar">
    <button class="ico main" id="play" aria-label="Play or pause"></button>
    <button class="ico" id="restart" aria-label="Restart"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/></svg></button>
    <div class="seg" id="speed" role="group" aria-label="Playback speed">
      <button data-v="0.5">0.5×</button><button data-v="1" class="on">1×</button><button data-v="2">2×</button>
    </div>
    <input id="scrub" type="range" min="0" max="1000" value="0" aria-label="Timeline">
    <span id="clock">0.0 ms</span>
  </div>
  <div id="key"></div>
</div>
<script>
const D = __DATA__;
const C = {bg:'#0a0f1c', panel:'#0f172a', line:'#1c2742', ink:'#e8eefc', muted:'#8693b0', faint:'#2a3858',
           tcp:'#5aa2ff', udp:'#ff9158', bad:'#ff5d73', node:'#141f38'};
const SANS = 'Inter, system-ui, sans-serif', MONO = '"JetBrains Mono", ui-monospace, monospace';
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const H = 490, PLAY_SECONDS = 14, END = D.end, d = D.d;
const TCP_H = 252, UDP_H = 200, GAP = 10, TOP = 8;
let W = 900, T = 0, speed = 1, last = null;
let playing = !(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

function resize(){
  const dpr = window.devicePixelRatio || 1;
  W = Math.max(320, document.getElementById('stage').clientWidth);
  cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + 'px';
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  draw();
}
window.addEventListener('resize', resize);
const narrow = () => W < 620;

// ---- drawing helpers ---------------------------------------------------------
const f = (s, w, fam) => `${w || 400} ${s}px ${fam || SANS}`;
function rr(x, y, w, h, r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();}
function txt(s, x, y, size, col, align, w, fam){ctx.font = f(size, w, fam); ctx.fillStyle = col; ctx.textAlign = align || 'left'; ctx.textBaseline = 'middle'; ctx.fillText(s, x, y);}
function tw(s, size, w, fam){ctx.font = f(size, w, fam); return ctx.measureText(s).width;}
function glow(col, blur){ctx.shadowColor = col; ctx.shadowBlur = blur;}
function noGlow(){ctx.shadowBlur = 0; ctx.shadowColor = 'transparent';}
function pkt(x, y, col, retx){            // data packet: a small glowing capsule
  glow(col, 9); ctx.fillStyle = col; rr(x - 5, y - 3.2, 10, 6.4, 3); ctx.fill(); noGlow();
  if (retx){ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.4; rr(x - 5, y - 3.2, 10, 6.4, 3); ctx.stroke();}
}
function ack(x, y, col){ctx.globalAlpha = .9; ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(x, y, 3, 0, 7); ctx.stroke(); ctx.globalAlpha = 1;}
function burst(x, y, a){                   // a lost packet: expanding ring + cross
  const r = 4 + 14 * (1 - a);
  ctx.globalAlpha = a * .8; ctx.strokeStyle = C.bad; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.stroke();
  ctx.globalAlpha = Math.min(1, a * 1.6); ctx.lineWidth = 2.4; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(x-4.5, y-4.5); ctx.lineTo(x+4.5, y+4.5); ctx.moveTo(x+4.5, y-4.5); ctx.lineTo(x-4.5, y+4.5); ctx.stroke();
  ctx.globalAlpha = 1;
}
function pill(s, x, y, col, align){
  const w = tw(s, 11.5, 600) + 18, x0 = align === 'right' ? x - w : (align === 'center' ? x - w / 2 : x);
  ctx.globalAlpha = .16; ctx.fillStyle = col; rr(x0, y - 11, w, 22, 11); ctx.fill(); ctx.globalAlpha = 1;
  ctx.strokeStyle = col; ctx.globalAlpha = .7; ctx.lineWidth = 1; rr(x0 + .5, y - 10.5, w - 1, 21, 10.5); ctx.stroke(); ctx.globalAlpha = 1;
  txt(s, x0 + 9, y + .5, 11.5, col, 'left', 600);
}
const dropFrac = (seq, queue) => queue ? 0.5 : 0.3 + 0.4 * ((seq * 2654435761 % 1000) / 1000);

// ---- one protocol's lane ----------------------------------------------------------
function lane(P, isTcp, y0, h){
  const col = isTcp ? C.tcp : C.udp, px = 8, pw = W - 16;
  const m = narrow() ? 64 : 84, nw = narrow() ? 62 : 76, nh = 56;
  const xc = px + m, xs = px + pw - m, x1 = xc + nw/2 + 8, x2 = xs - nw/2 - 8, len = x2 - x1;
  const mid = y0 + 90, yf = mid - 11, yb = mid + 11, off = isTcp ? D.off : 0;

  ctx.fillStyle = C.panel; rr(px, y0, pw, h, 16); ctx.fill();
  ctx.strokeStyle = C.line; ctx.lineWidth = 1; rr(px + .5, y0 + .5, pw - 1, h - 1, 16); ctx.stroke();

  // title, tagline, status
  txt(isTcp ? 'TCP' : 'UDP', px + 20, y0 + 28, 17, C.ink, 'left', 700);
  const w1 = tw(isTcp ? 'TCP' : 'UDP', 17, 700);
  if (!narrow()) txt(isTcp ? 'reliable  ·  ordered  ·  congestion-controlled' : 'connectionless  ·  no recovery  ·  fixed pace',
                     px + 20 + w1 + 14, y0 + 29, 12.5, C.muted);
  const done = T >= P.end;
  const st = done ? '✓ finished in ' + (P.end * 1000).toFixed(0) + ' ms'
           : isTcp ? (T < off ? 'handshake…' : 'established') : 'sending';
  pill(st, px + pw - 20, y0 + 28, col, 'right');

  // lanes and endpoints
  ctx.setLineDash([2, 6]); ctx.strokeStyle = C.faint; ctx.lineWidth = 1.4;
  for (const y of [yf, yb]){ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(x2, y); ctx.stroke();}
  ctx.setLineDash([]);
  if (D.bandwidth > 0){
    const bx = x1 + len / 2;
    ctx.fillStyle = '#1a2646'; ctx.strokeStyle = '#34476f'; rr(bx - 7, mid - 27, 14, 54, 6); ctx.fill(); ctx.stroke();
    txt(D.bandwidth + ' Mbps · queue ' + D.buffer, bx, mid - 38, 10.5, C.muted, 'center', 500);
  }
  for (const [x, lab] of [[xc, 'SENDER'], [xs, 'RECEIVER']]){
    ctx.fillStyle = C.node; ctx.strokeStyle = '#26365b'; ctx.lineWidth = 1.2; rr(x - nw/2, mid - nh/2, nw, nh, 12); ctx.fill(); ctx.stroke();
    ctx.fillStyle = col; ctx.globalAlpha = .9; rr(x - 10, mid - 14, 20, 4, 2); ctx.fill(); rr(x - 10, mid - 6, 14, 4, 2); ctx.fill(); ctx.globalAlpha = 1;
    ctx.font = f(9.5, 600); ctx.letterSpacing = '1.2px'; txt(lab, x, mid + 15, 9.5, C.muted, 'center', 600); ctx.letterSpacing = '0px';
  }

  // TCP handshake
  if (isTcp){
    for (const [a, b, dir, lab] of [[0, d, 'f', 'SYN'], [d, 2*d, 'b', 'SYN-ACK'], [2*d, 3*d, 'f', 'ACK']]){
      if (T < a || T > b) continue;
      const k = (T - a) / (b - a), x = dir === 'f' ? x1 + k * len : x2 - k * len, y = dir === 'f' ? yf : yb;
      glow(C.tcp, 8); ctx.fillStyle = C.tcp; rr(x - 5.5, y - 5.5, 11, 11, 3.5); ctx.fill(); noGlow();
      txt(lab, x, y + (dir === 'f' ? -16 : 18), 11, C.ink, 'center', 600);
    }
  }

  // packets in flight
  const cells = [], fwd = [], xdur = END * 0.035;
  let acked = 0, retxN = 0, lost = 0;
  for (const [seq, sends, arr, ak] of P.pk){
    const t0 = sends[0][0], isRetx = sends.length > 1;
    let state = T >= t0 ? 'fly' : 'wait';
    if (ak !== null && ak <= T){state = 'ack'; acked++;}
    sends.forEach(([ts, dr, q], i) => {
      if (dr){
        const k = dropFrac(seq, q), tdie = ts + d * k;
        if (T >= tdie){ if (isTcp) retxN++; else { state = 'lost'; lost++; } }
        if (T >= ts && T < tdie){ fwd.push([x1 + len * k * ((T - ts) / (tdie - ts)), i > 0]); }
        else if (T >= tdie && T < tdie + xdur){ burst(x1 + len * k, yf, 1 - (T - tdie) / xdur); }
      } else if (arr !== null && T >= ts && T <= arr){
        fwd.push([x1 + len * ((T - ts) / Math.max(arr - ts, 1e-9)), i > 0]);
      }
    });
    if (arr !== null && ak !== null && T > arr && T <= ak){ ack(x2 - len * ((T - arr) / Math.max(ak - arr, 1e-9)), yb, col); }
    cells.push([state, isRetx]);
  }

  // a window of packets leaves back to back: keep them readable as a train, in order
  fwd.sort((a, b) => b[0] - a[0]);
  for (let i = 1; i < fwd.length; i++) fwd[i][0] = Math.min(fwd[i][0], fwd[i - 1][0] - 13);
  for (const [x, rx] of fwd) if (x >= x1 - 4) pkt(x, yf, col, rx);

  // stall banner (TCP): sender paused while a lost packet is recovered
  if (isTcp && P.stalls.some(([a, b]) => T >= a && T < b))
    pill('loss recovery — sender paused', (x1 + x2) / 2, mid - 44, C.bad, 'center');

  // packet fate strip: one cell per packet
  const sx = px + 20, sw = pw - 40, n = cells.length, gap = sw / n > 7 ? 2 : 1, cw = (sw - gap * (n - 1)) / n, sy = y0 + 150;
  ctx.font = f(9.5, 600); ctx.letterSpacing = '1.2px'; txt(narrow() ? 'PACKETS' : 'PACKET FATE', sx, sy - 11, 9.5, C.muted, 'left', 600); ctx.letterSpacing = '0px';
  const summary = narrow() ? (isTcp ? `${acked}/${n} · ${retxN} resent` : `${acked}/${n} · ${lost} lost`)
    : isTcp ? `${acked}/${n} delivered  ·  ${retxN} retransmitted` : `${acked}/${n} delivered  ·  ${lost} lost`;
  txt(summary, sx + sw, sy - 11, 11.5, C.ink, 'right', 500, MONO);
  cells.forEach(([s, rx], i) => {
    const x = sx + i * (cw + gap);
    ctx.globalAlpha = s === 'wait' ? .5 : s === 'fly' ? .32 : 1;
    ctx.fillStyle = s === 'lost' ? C.bad : s === 'wait' ? C.faint : col;
    rr(x, sy, cw, 13, Math.min(3, cw / 2)); ctx.fill(); ctx.globalAlpha = 1;
    if (rx && s === 'ack'){ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(x + cw / 2, sy + 6.5, Math.min(2, cw / 3), 0, 7); ctx.fill();}
  });

  // congestion window (TCP) / constant pace note (UDP)
  const cy0 = y0 + 190;
  if (isTcp){
    const ch = 44, cx0 = sx, cx1 = sx + sw;
    ctx.font = f(9.5, 600); ctx.letterSpacing = '1.2px'; txt(narrow() ? 'WINDOW' : 'CONGESTION WINDOW', cx0, cy0 - 5, 9.5, C.muted, 'left', 600); ctx.letterSpacing = '0px';
    for (const [a, b] of P.stalls){ if (a > T) break;
      const xa = cx0 + (cx1 - cx0) * a / END, xb = cx0 + (cx1 - cx0) * Math.min(b, T) / END;
      ctx.fillStyle = C.bad; ctx.globalAlpha = .16; ctx.fillRect(xa, cy0 + 4, Math.max(xb - xa, 1), ch); ctx.globalAlpha = 1; }
    let cur = 10, px_ = null, py_ = null; const pts = [];
    for (const [t, c] of P.cwnd){ if (t > T) break; cur = c; pts.push([cx0 + (cx1 - cx0) * t / END, cy0 + 4 + ch - ch * Math.min(c / D.maxw, 1)]); }
    if (pts.length){
      const g = ctx.createLinearGradient(0, cy0 + 4, 0, cy0 + 4 + ch); g.addColorStop(0, 'rgba(90,162,255,.30)'); g.addColorStop(1, 'rgba(90,162,255,0)');
      ctx.beginPath(); ctx.moveTo(pts[0][0], cy0 + 4 + ch); let prev = cy0 + 4 + ch;
      for (const [x, y] of pts){ ctx.lineTo(x, prev); ctx.lineTo(x, y); prev = y; }
      ctx.lineTo(cx0 + (cx1 - cx0) * Math.min(T / END, 1), prev); ctx.lineTo(cx0 + (cx1 - cx0) * Math.min(T / END, 1), cy0 + 4 + ch); ctx.closePath(); ctx.fillStyle = g; ctx.fill();
      ctx.beginPath(); ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.lineJoin = 'round'; prev = null;
      for (const [x, y] of pts){ if (prev === null) ctx.moveTo(x, y); else {ctx.lineTo(x, prev); ctx.lineTo(x, y);} prev = y; }
      ctx.lineTo(cx0 + (cx1 - cx0) * Math.min(T / END, 1), prev); ctx.stroke();
    }
    ctx.strokeStyle = C.faint; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(cx0, cy0 + 4 + ch); ctx.lineTo(cx1, cy0 + 4 + ch); ctx.stroke();
    const cx = cx0 + (cx1 - cx0) * Math.min(T / END, 1);
    ctx.strokeStyle = 'rgba(232,238,252,.45)'; ctx.beginPath(); ctx.moveTo(cx, cy0 + 4); ctx.lineTo(cx, cy0 + 4 + ch); ctx.stroke();
    txt(narrow() ? `${cur.toFixed(0)} / ${D.maxw}` : `window ${cur.toFixed(1)} of ${D.maxw} packets`, cx1, cy0 - 5, 11.5, C.ink, 'right', 500, MONO);
  } else {
    txt(narrow() ? `Fixed pace, ${D.rate.toLocaleString()} packets/s. No recovery.`
                 : `Sends ${D.rate.toLocaleString()} packets/s whatever happens. No window, no acknowledgment-driven pacing, no recovery.`,
        sx, y0 + 178, 12, C.muted, 'left', 400);
  }
}

function draw(){
  ctx.clearRect(0, 0, W, H);
  lane(D.tcp, true, TOP, TCP_H);
  lane(D.udp, false, TOP + TCP_H + GAP, UDP_H);
  document.getElementById('clock').textContent = (T * 1000).toFixed(1) + ' ms';
  const s = document.getElementById('scrub'); s.value = Math.round(1000 * T / END); s.style.setProperty('--p', (T / END * 100) + '%');
}

// ---- playback ----------------------------------------------------------------------
const PLAY = '<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5z"/></svg>';
const PAUSE = '<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4.5" height="16" rx="1.2"/><rect x="13.5" y="4" width="4.5" height="16" rx="1.2"/></svg>';
const btn = document.getElementById('play');
const setIcon = () => btn.innerHTML = playing ? PAUSE : PLAY;
function frame(now){
  if (last === null) last = now;
  const dt = (now - last) / 1000; last = now;
  if (playing){
    T += dt * speed * END / PLAY_SECONDS;
    if (T >= END){T = END; playing = false; setIcon();}
    draw();
  }
  requestAnimationFrame(frame);
}
btn.onclick = () => { if (T >= END){T = 0;} playing = !playing; setIcon(); draw(); };
document.getElementById('restart').onclick = () => { T = 0; playing = true; setIcon(); draw(); };
document.getElementById('scrub').oninput = e => { T = END * e.target.value / 1000; playing = false; setIcon(); draw(); };
document.querySelectorAll('#speed button').forEach(b => b.onclick = () => {
  speed = parseFloat(b.dataset.v); document.querySelectorAll('#speed button').forEach(x => x.classList.toggle('on', x === b));
});
document.getElementById('key').innerHTML = [
  ['<rect x="1" y="4" width="12" height="6" rx="3" fill="#8693b0"/>', 'data packet'],
  ['<circle cx="7" cy="7" r="3.5" fill="none" stroke="#8693b0" stroke-width="1.5"/>', 'acknowledgment'],
  ['<rect x="1" y="4" width="12" height="6" rx="3" fill="#8693b0" stroke="#fff" stroke-width="1.4"/>', 'retransmission'],
  ['<path d="M3 3l8 8M11 3l-8 8" stroke="#ff5d73" stroke-width="2.2" stroke-linecap="round"/>', 'packet lost'],
].map(([svg, l]) => `<span><svg width="14" height="14" viewBox="0 0 14 14">${svg}</svg>${l}</span>`).join('');
function fit(){ try { const h = document.getElementById('stage').offsetHeight + 24; window.frameElement.style.height = h + 'px'; } catch (e) {} }
setIcon(); resize(); fit();
if (window.ResizeObserver) new ResizeObserver(fit).observe(document.getElementById('stage'));
if (document.fonts) document.fonts.ready.then(draw);
requestAnimationFrame(frame);
</script></body></html>
"""
