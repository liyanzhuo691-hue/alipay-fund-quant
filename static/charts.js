/* Self-contained HiDPI Canvas Chart Engine (Zero CDN dependencies) */

window.QCharts = (function () {
  const PALETTE = [
    "#3b82f6", "#ef4444", "#f59e0b", "#10b981", "#a855f7",
    "#06b6d4", "#f97316", "#ec4899", "#84cc16", "#64748b"
  ];

  function themeColors() {
    const isLight = document.body.classList.contains("light");
    return {
      text: isLight ? "#334155" : "#94a3b8",
      textStrong: isLight ? "#0f172a" : "#e2e8f0",
      grid: isLight ? "#e2e8f0" : "#1f2a3f",
      axis: isLight ? "#cbd5e1" : "#334155",
      up: isLight ? "#dc2626" : "#ef4444",
      down: isLight ? "#059669" : "#10b981",
      bg: isLight ? "#ffffff" : "#151d2e",
    };
  }

  function setupCanvas(container) {
    let canvas = container.querySelector("canvas");
    if (!canvas) {
      canvas = document.createElement("canvas");
      container.innerHTML = "";
      container.appendChild(canvas);
    }
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(container.clientWidth || 400, 120);
    const h = Math.max(container.clientHeight || 240, 120);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { canvas, ctx, w, h };
  }

  function getTooltip() {
    let tip = document.getElementById("chart-tooltip");
    if (!tip) {
      tip = document.createElement("div");
      tip.id = "chart-tooltip";
      tip.className = "chart-tooltip";
      document.body.appendChild(tip);
    }
    return tip;
  }

  function showTip(evt, html) {
    const tip = getTooltip();
    tip.innerHTML = html;
    tip.style.display = "block";
    const pad = 14;
    let x = evt.clientX + pad;
    let y = evt.clientY + pad;
    if (x + 240 > window.innerWidth) x = evt.clientX - 240;
    if (y + 160 > window.innerHeight) y = evt.clientY - 120;
    tip.style.left = Math.max(8, x) + "px";
    tip.style.top = Math.max(8, y) + "px";
  }

  function hideTip() {
    const tip = document.getElementById("chart-tooltip");
    if (tip) tip.style.display = "none";
  }

  function niceTicks(minV, maxV, count = 5) {
    if (!isFinite(minV) || !isFinite(maxV)) return [0, 1];
    if (Math.abs(maxV - minV) < 1e-9) {
      minV -= 1;
      maxV += 1;
    }
    const span = maxV - minV;
    const rawStep = span / count;
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let step = mag;
    if (norm > 5) step = 10 * mag;
    else if (norm > 2) step = 5 * mag;
    else if (norm > 1) step = 2 * mag;
    const start = Math.floor(minV / step) * step;
    const ticks = [];
    for (let v = start; v <= maxV + step * 0.5; v += step) {
      ticks.push(v);
    }
    return ticks;
  }

  function drawLineChart(container, opts) {
    // opts: { labels, series: [{name, data, color, fill, dash}], yFormat, zeroLine }
    if (!container) return;
    const { labels = [], series = [], yFormat = (v) => v.toFixed(2), zeroLine = false } = opts;
    if (!labels.length || !series.length) {
      container.innerHTML = `<div class="muted" style="padding:40px;text-align:center;">暂无图表数据</div>`;
      return;
    }
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const pad = { top: 20, right: 18, bottom: 28, left: 62 };
    const pw = w - pad.left - pad.right;
    const ph = h - pad.top - pad.bottom;

    let minV = Infinity, maxV = -Infinity;
    for (const s of series) {
      for (const v of s.data) {
        if (v !== null && v !== undefined && isFinite(v)) {
          if (v < minV) minV = v;
          if (v > maxV) maxV = v;
        }
      }
    }
    if (!isFinite(minV)) { minV = 0; maxV = 1; }
    if (zeroLine) { minV = Math.min(minV, 0); maxV = Math.max(maxV, 0); }
    const margin = (maxV - minV) * 0.08 || 0.1;
    minV -= margin;
    maxV += margin;
    const ticks = niceTicks(minV, maxV, 4);
    minV = Math.min(minV, ticks[0]);
    maxV = Math.max(maxV, ticks[ticks.length - 1]);

    const xAt = (i) => pad.left + (labels.length <= 1 ? pw / 2 : (i / (labels.length - 1)) * pw);
    const yAt = (v) => pad.top + ph - ((v - minV) / (maxV - minV)) * ph;

    // Grid & Y labels
    ctx.font = "11px ui-monospace, Consolas, monospace";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const t of ticks) {
      const y = yAt(t);
      if (y < pad.top - 2 || y > h - pad.bottom + 2) continue;
      ctx.strokeStyle = tc.grid;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillStyle = tc.text;
      ctx.fillText(yFormat(t), pad.left - 8, y);
    }

    if (zeroLine && minV < 0 && maxV > 0) {
      const zy = yAt(0);
      ctx.strokeStyle = tc.axis;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(pad.left, zy);
      ctx.lineTo(w - pad.right, zy);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // X labels
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = tc.text;
    const xCount = Math.min(6, labels.length);
    for (let k = 0; k < xCount; k++) {
      const idx = Math.round((k / Math.max(1, xCount - 1)) * (labels.length - 1));
      ctx.fillText(String(labels[idx]).slice(0, 10), xAt(idx), h - pad.bottom + 8);
    }

    // Lines
    series.forEach((s, si) => {
      const color = s.color || PALETTE[si % PALETTE.length];
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = s.width || 2;
      if (s.dash) ctx.setLineDash(s.dash);
      ctx.beginPath();
      let started = false;
      let firstX = 0, lastX = 0;
      for (let i = 0; i < labels.length; i++) {
        const v = s.data[i];
        if (v === null || v === undefined || !isFinite(v)) {
          started = false;
          continue;
        }
        const x = xAt(i), y = yAt(v);
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
          firstX = x;
        } else {
          ctx.lineTo(x, y);
        }
        lastX = x;
      }
      ctx.stroke();
      ctx.setLineDash([]);

      if (s.fill) {
        const baseY = zeroLine ? yAt(0) : pad.top + ph;
        ctx.lineTo(lastX, baseY);
        ctx.lineTo(firstX, baseY);
        ctx.closePath();
        ctx.fillStyle = s.fill;
        ctx.fill();
      }
      ctx.restore();
    });

    // Save state for hover
    canvas.onmousemove = (evt) => {
      const rect = canvas.getBoundingClientRect();
      const mx = evt.clientX - rect.left;
      if (mx < pad.left || mx > w - pad.right) { hideTip(); return; }
      const ratio = (mx - pad.left) / pw;
      const idx = Math.max(0, Math.min(labels.length - 1, Math.round(ratio * (labels.length - 1))));
      let html = `<div style="font-weight:600;margin-bottom:4px;color:#cbd5e1;">${labels[idx]}</div>`;
      series.forEach((s, si) => {
        const v = s.data[idx];
        if (v === null || v === undefined || !isFinite(v)) return;
        const c = s.color || PALETTE[si % PALETTE.length];
        html += `<div><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${c};margin-right:6px;"></span>${s.name}: <b>${yFormat(v)}</b></div>`;
      });
      showTip(evt, html);
    };
    canvas.onmouseleave = hideTip;
  }

  function drawHBarChart(container, items, opts = {}) {
    // items: [{label, value}]
    if (!container) return;
    if (!items.length) {
      container.innerHTML = `<div class="muted" style="padding:30px;text-align:center;">暂无数据</div>`;
      return;
    }
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const pad = { top: 10, right: 56, bottom: 10, left: 82 };
    const pw = w - pad.left - pad.right;
    const ph = h - pad.top - pad.bottom;
    const maxAbs = Math.max(...items.map((x) => Math.abs(x.value)), 0.01);
    const hasNeg = items.some((x) => x.value < 0);
    const zeroX = hasNeg ? pad.left + pw * 0.42 : pad.left;
    const posSpan = hasNeg ? pw * 0.58 : pw;
    const negSpan = hasNeg ? pw * 0.42 : 0;

    const rowH = ph / items.length;
    const barH = Math.min(18, Math.max(8, rowH * 0.6));
    const fmt = opts.format || ((v) => (v * 100).toFixed(2) + "%");

    ctx.strokeStyle = tc.axis;
    ctx.beginPath();
    ctx.moveTo(zeroX, pad.top);
    ctx.lineTo(zeroX, h - pad.bottom);
    ctx.stroke();

    ctx.font = "11.5px -apple-system, 'PingFang SC', sans-serif";
    items.forEach((it, i) => {
      const cy = pad.top + i * rowH + rowH / 2;
      const isUp = it.value >= 0;
      const bw = Math.max(2, (Math.abs(it.value) / maxAbs) * (isUp ? posSpan : negSpan));
      const bx = isUp ? zeroX : zeroX - bw;
      ctx.fillStyle = isUp ? tc.up : tc.down;
      ctx.beginPath();
      ctx.roundRect ? ctx.roundRect(bx, cy - barH / 2, bw, barH, 3) : ctx.rect(bx, cy - barH / 2, bw, barH);
      ctx.fill();

      ctx.fillStyle = tc.textStrong;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(it.label.slice(0, 6), pad.left - 8, cy);

      ctx.fillStyle = isUp ? tc.up : tc.down;
      ctx.font = "11px ui-monospace, Consolas, monospace";
      ctx.textAlign = isUp ? "left" : "right";
      ctx.fillText((it.value > 0 ? "+" : "") + fmt(it.value), isUp ? bx + bw + 6 : bx - 6, cy);
      ctx.font = "11.5px -apple-system, 'PingFang SC', sans-serif";
    });
    canvas.onmousemove = null;
    canvas.onmouseleave = hideTip;
  }

  function drawScatterChart(container, points, onPointClick) {
    // points: [{code, name, vol, ret_1y, sharpe, sector}]
    if (!container) return;
    if (!points.length) {
      container.innerHTML = `<div class="muted" style="padding:40px;text-align:center;">暂无数据</div>`;
      return;
    }
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const pad = { top: 20, right: 24, bottom: 38, left: 56 };
    const pw = w - pad.left - pad.right;
    const ph = h - pad.top - pad.bottom;

    const xs = points.map((p) => p.vol);
    const ys = points.map((p) => p.ret_1y);
    const minX = Math.max(0, Math.min(...xs) - 0.02);
    const maxX = Math.max(...xs) + 0.03;
    const minY = Math.min(...ys, 0) - 0.03;
    const maxY = Math.max(...ys, 0.05) + 0.04;

    const xAt = (v) => pad.left + ((v - minX) / Math.max(1e-6, maxX - minX)) * pw;
    const yAt = (v) => pad.top + ph - ((v - minY) / Math.max(1e-6, maxY - minY)) * ph;

    // Grid
    ctx.font = "11px ui-monospace, Consolas, monospace";
    const yTicks = niceTicks(minY, maxY, 4);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const t of yTicks) {
      const y = yAt(t);
      if (y < pad.top - 2 || y > h - pad.bottom + 2) continue;
      ctx.strokeStyle = tc.grid;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillStyle = tc.text;
      ctx.fillText((t * 100).toFixed(0) + "%", pad.left - 8, y);
    }

    const xTicks = niceTicks(minX, maxX, 4);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const t of xTicks) {
      const x = xAt(t);
      if (x < pad.left - 2 || x > w - pad.right + 2) continue;
      ctx.strokeStyle = tc.grid;
      ctx.beginPath();
      ctx.moveTo(x, pad.top);
      ctx.lineTo(x, h - pad.bottom);
      ctx.stroke();
      ctx.fillStyle = tc.text;
      ctx.fillText((t * 100).toFixed(0) + "%", x, h - pad.bottom + 7);
    }

    ctx.fillStyle = tc.text;
    ctx.font = "11px -apple-system, 'PingFang SC', sans-serif";
    ctx.fillText("年化波动率 (风险 →)", pad.left + pw / 2, h - 14);

    // Zero return line
    if (minY < 0 && maxY > 0) {
      ctx.strokeStyle = tc.axis;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(pad.left, yAt(0));
      ctx.lineTo(w - pad.right, yAt(0));
      ctx.stroke();
      ctx.setLineDash([]);
    }

    const sectorColors = {};
    let ci = 0;
    const hitList = [];
    points.forEach((p) => {
      if (!sectorColors[p.sector]) sectorColors[p.sector] = PALETTE[ci++ % PALETTE.length];
      const cx = xAt(p.vol);
      const cy = yAt(p.ret_1y);
      const r = Math.max(5.5, Math.min(13, 6 + Math.max(0, p.sharpe) * 4.5));
      ctx.fillStyle = sectorColors[p.sector];
      ctx.globalAlpha = 0.84;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1.0;
      ctx.strokeStyle = tc.bg;
      ctx.lineWidth = 1.2;
      ctx.stroke();

      ctx.fillStyle = tc.textStrong;
      ctx.font = "10.5px -apple-system, 'PingFang SC', sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      if (points.length <= 26) {
        ctx.fillText(p.name.slice(0, 4), cx + r + 3, cy);
      }
      hitList.push({ cx, cy, r, p });
    });

    canvas.onmousemove = (evt) => {
      const rect = canvas.getBoundingClientRect();
      const mx = evt.clientX - rect.left;
      const my = evt.clientY - rect.top;
      let hit = null;
      let bestD = 18;
      for (const h of hitList) {
        const d = Math.hypot(mx - h.cx, my - h.cy);
        if (d < Math.max(h.r + 5, 10) && d < bestD) { bestD = d; hit = h; }
      }
      canvas.style.cursor = hit ? "pointer" : "default";
      if (!hit) { hideTip(); return; }
      const p = hit.p;
      showTip(evt,
        `<div style="font-weight:700;margin-bottom:3px;">${p.name} (${p.code})</div>` +
        `<div>板块：${p.sector} · ${p.type}</div>` +
        `<div>近1年收益：<b style="color:${p.ret_1y>=0?'#ef4444':'#10b981'}">${(p.ret_1y*100).toFixed(2)}%</b></div>` +
        `<div>年化波动率：<b>${(p.vol*100).toFixed(2)}%</b></div>` +
        `<div>夏普比率：<b>${p.sharpe.toFixed(2)}</b></div>` +
        `<div style="color:#94a3b8;margin-top:3px;">点击查看量化详情</div>`
      );
    };
    canvas.onclick = (evt) => {
      if (!onPointClick) return;
      const rect = canvas.getBoundingClientRect();
      const mx = evt.clientX - rect.left;
      const my = evt.clientY - rect.top;
      for (const h of hitList) {
        if (Math.hypot(mx - h.cx, my - h.cy) < Math.max(h.r + 5, 10)) {
          onPointClick(h.p.code);
          return;
        }
      }
    };
    canvas.onmouseleave = hideTip;
  }

  function drawHeatmap(container, corr) {
    if (!container) return;
    const { codes = [], names = [], matrix = [] } = corr || {};
    if (!codes.length) {
      container.innerHTML = `<div class="muted" style="padding:30px;text-align:center;">至少需要2只基金计算相关性</div>`;
      return;
    }
    const n = codes.length;
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const labelW = Math.min(96, Math.max(66, w * 0.2));
    const topH = 38;
    const cw = (w - labelW - 10) / n;
    const ch = (h - topH - 10) / n;

    ctx.font = "11px -apple-system, 'PingFang SC', sans-serif";
    for (let i = 0; i < n; i++) {
      const label = (names[i] || codes[i]).slice(0, 6);
      ctx.fillStyle = tc.textStrong;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(label, labelW - 8, topH + i * ch + ch / 2);

      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(label, labelW + i * cw + cw / 2, topH - 6);

      for (let j = 0; j < n; j++) {
        const val = matrix[i][j];
        // Red for high positive correlation, green/blue for low/negative
        let bg;
        if (i === j) bg = "rgba(59, 130, 246, 0.35)";
        else if (val >= 0) {
          const alpha = Math.min(0.85, 0.12 + val * 0.75);
          bg = `rgba(239, 68, 68, ${alpha.toFixed(2)})`;
        } else {
          const alpha = Math.min(0.85, 0.12 + Math.abs(val) * 0.75);
          bg = `rgba(16, 185, 129, ${alpha.toFixed(2)})`;
        }
        ctx.fillStyle = bg;
        ctx.fillRect(labelW + j * cw + 1, topH + i * ch + 1, cw - 2, ch - 2);

        ctx.fillStyle = (Math.abs(val) > 0.55 && i !== j) ? "#ffffff" : tc.textStrong;
        ctx.font = "11.5px ui-monospace, Consolas, monospace";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(val.toFixed(2), labelW + j * cw + cw / 2, topH + i * ch + ch / 2);
        ctx.font = "11px -apple-system, 'PingFang SC', sans-serif";
      }
    }
    canvas.onmousemove = null;
    canvas.onmouseleave = hideTip;
  }

  function drawDonut(container, items) {
    // items: [{name, weight, value}]
    if (!container) return;
    if (!items.length) {
      container.innerHTML = `<div class="muted" style="padding:30px;text-align:center;">暂无持仓</div>`;
      return;
    }
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const cx = Math.min(w * 0.32, 118);
    const cy = h / 2;
    const rOuter = Math.min(cx - 12, h / 2 - 14, 86);
    const rInner = rOuter * 0.56;

    let start = -Math.PI / 2;
    items.forEach((it, idx) => {
      const slice = it.weight * Math.PI * 2;
      ctx.beginPath();
      ctx.arc(cx, cy, rOuter, start, start + slice);
      ctx.arc(cx, cy, rInner, start + slice, start, true);
      ctx.closePath();
      ctx.fillStyle = PALETTE[idx % PALETTE.length];
      ctx.fill();
      start += slice;
    });

    ctx.fillStyle = tc.textStrong;
    ctx.font = "bold 13px -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("权重分布", cx, cy);

    // Legend
    const lx = cx + rOuter + 24;
    let ly = Math.max(18, cy - (items.length * 22) / 2);
    ctx.textAlign = "left";
    items.slice(0, 8).forEach((it, idx) => {
      ctx.fillStyle = PALETTE[idx % PALETTE.length];
      ctx.fillRect(lx, ly - 5, 10, 10);
      ctx.fillStyle = tc.textStrong;
      ctx.font = "12px -apple-system, 'PingFang SC', sans-serif";
      ctx.fillText(`${it.name}  ${(it.weight * 100).toFixed(1)}%`, lx + 16, ly);
      ly += 22;
    });
    canvas.onmousemove = null;
    canvas.onmouseleave = hideTip;
  }

  function drawRadar(container, scores, labels) {
    if (!container) return;
    const { canvas, ctx, w, h } = setupCanvas(container);
    const tc = themeColors();
    const cx = w / 2;
    const cy = h / 2 + 4;
    const radius = Math.min(w, h) * 0.34;
    const n = labels.length;

    // Grid rings
    for (let lv = 1; lv <= 4; lv++) {
      const r = (radius * lv) / 4;
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const a = -Math.PI / 2 + (i * Math.PI * 2) / n;
        const x = cx + Math.cos(a) * r;
        const y = cy + Math.sin(a) * r;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.strokeStyle = tc.grid;
      ctx.stroke();
    }

    // Axes & labels
    ctx.font = "11.5px -apple-system, 'PingFang SC', sans-serif";
    ctx.fillStyle = tc.textStrong;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + (i * Math.PI * 2) / n;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(a) * radius, cy + Math.sin(a) * radius);
      ctx.strokeStyle = tc.grid;
      ctx.stroke();
      const lx = cx + Math.cos(a) * (radius + 20);
      const ly = cy + Math.sin(a) * (radius + 16);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(`${labels[i]} ${Math.round(scores[i])}`, lx, ly);
    }

    // Polygon
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + (i * Math.PI * 2) / n;
      const r = radius * (Math.max(5, Math.min(100, scores[i])) / 100);
      const x = cx + Math.cos(a) * r;
      const y = cy + Math.sin(a) * r;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fillStyle = "rgba(59, 130, 246, 0.28)";
    ctx.fill();
    ctx.strokeStyle = "#3b82f6";
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  return {
    PALETTE,
    drawLineChart,
    drawHBarChart,
    drawScatterChart,
    drawHeatmap,
    drawDonut,
    drawRadar,
  };
})();
