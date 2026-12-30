/* 支付宝 A股基金量化工作台 - Frontend SPA Controller */

window.App = (function () {
  const state = {
    view: "overview",
    presets: null,
    overview: null,
    fundPreset: "balanced",
    fundList: [],
    fundSort: { key: "score", dir: -1 },
    stockPreset: "all_weather",
    stockList: [],
    stockSort: { key: "score", dir: -1 },
    compareCodes: ["005827", "000311", "007300"],
    watchlist: new Set(),
    portfolio: null,
    lastBt: null,
    lastFee: null,
    lastCompare: null,
    lastDrawerFund: null,
    lastAdvisor: null,
    lastNews: null,
    newsSector: "全部",
    ssImages: [],
    ssParsed: [],
  };

  const VIEW_META = {
    overview: ["市场总览", "A股宽基基准、板块动量与基金风险收益分布"],
    advisor: ["每日调仓建议", "融合量化技术面 × 风险费率纪律 × 每日财经消息"],
    news: ["财经快讯", "新浪7×24 / 东方财富实时快讯、赛道标签与情绪筛选"],
    funds: ["智能选基", "多因子百分位打分 · 贴合支付宝公募基金筛选"],
    stocks: ["A股选股 / 以股选基", "多因子价值/质量/成长/动量筛选与重仓基金反查"],
    backtest: ["定投回测与费率", "普通定投 vs 均线智能定投 vs 止盈定投 & A/C类盈亏平衡"],
    portfolio: ["持仓体检与穿透", "重仓A股穿透、相关性热力图与风险平价再平衡"],
    compare: ["基金对比", "多只基金归一化净值走势、相关性与核心指标 PK"],
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function fmtPct(v, digits = 2, showSign = false) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    const s = (v * 100).toFixed(digits) + "%";
    return showSign && v > 0 ? "+" + s : s;
  }
  function fmtNum(v, digits = 2) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    return Number(v).toFixed(digits);
  }
  function fmtMoney(v) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    return "¥" + Number(v).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function clsVal(v) {
    if (v === null || v === undefined || v === 0) return "";
    return v > 0 ? "up" : "down";
  }
  function sigClass(sig) {
    if (!sig) return "sig-neutral";
    if (sig.includes("重点") || sig.includes("强势") || sig.includes("转强")) return "sig-hot";
    if (sig.includes("低位") || sig.includes("低估") || sig.includes("红利")) return "sig-safe";
    if (sig.includes("顺势") || sig.includes("均衡")) return "sig-good";
    if (sig.includes("谨慎") || sig.includes("偏高")) return "sig-warn";
    return "sig-neutral";
  }

  function toast(msg, type = "info") {
    const wrap = $("toast-wrap");
    const el = document.createElement("div");
    el.className = "toast " + (type === "err" ? "err" : type === "ok" ? "ok" : "");
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 220); }, 3400);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (res.status === 401 && url !== "/api/auth/login") {
      location.href = "/login";
      throw new Error("请先登录");
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
    return data;
  }

  function updateDataSourceBadge(source, lastUpdated) {
    const pill = $("data-source-pill");
    const txt = $("data-source-text");
    pill.className = "status-pill " + (source === "live" ? "live" : source === "cache" ? "cache" : "");
    const label = source === "live" ? "实时公开行情" : source === "cache" ? "本地缓存行情" : "内置演示数据";
    txt.textContent = lastUpdated ? `${label} · ${lastUpdated.slice(5, 16)}` : label;
  }

  function updateCompareBadge() {
    $("compare-badge").textContent = state.compareCodes.length;
  }

  async function switchView(view) {
    state.view = view;
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".m-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
    const [t, d] = VIEW_META[view] || ["", ""];
    $("topbar-title").textContent = t;
    $("topbar-desc").textContent = d;
    if (window.innerWidth <= 780) window.scrollTo({ top: 0, behavior: "instant" });

    // Lazy load or redraw charts after container becomes visible
    requestAnimationFrame(async () => {
      if (view === "overview") await renderOverview();
      else if (view === "advisor") await loadAdvisor();
      else if (view === "news") await loadNewsPage();
      else if (view === "funds") { if (!state.fundList.length) await runFundScreen(); }
      else if (view === "stocks") { if (!state.stockList.length) await runStockScreen(); }
      else if (view === "backtest") {
        if (!state.lastBt) await runDcaBacktest();
        else drawBacktestChart();
        if (!state.lastFee) await runFeeCompare();
        else drawFeeChart();
      } else if (view === "portfolio") {
        await loadPortfolio();
      } else if (view === "compare") {
        await loadCompare();
      }
    });
  }

  // ---------------- OVERVIEW ----------------
  async function loadOverview() {
    state.overview = await api("/api/overview");
    updateDataSourceBadge(state.overview.data_source, state.overview.last_updated);
    await renderOverview();
  }

  async function renderOverview() {
    if (!state.overview) return;
    const o = state.overview;
    const b = o.benchmark;
    $("overview-kpis").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label"><span>${esc(b.name)}</span><span class="signal-tag sig-good">${esc(b.trend_signal)}</span></div>
        <div class="kpi-val num ${clsVal(b.daily_change)}">${fmtNum(b.latest, 2)}</div>
        <div class="kpi-sub">日涨跌 <b class="num ${clsVal(b.daily_change)}">${fmtPct(b.daily_change, 2, true)}</b> · 近1年 <b class="num ${clsVal(b.ret_1y)}">${fmtPct(b.ret_1y, 1, true)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>沪深300 历史分位(近3年)</span><span>最大回撤</span></div>
        <div class="kpi-val num">${fmtNum(b.nav_percentile, 1)}%</div>
        <div class="kpi-sub">区间最大回撤 <b class="num down">${fmtPct(b.max_drawdown, 2)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>基金池涨跌家数</span><span>共 ${o.fund_count} 只</span></div>
        <div class="kpi-val num"><span class="up">${o.up_count} 涨</span> <span class="dim">/</span> <span class="down">${o.down_count} 跌</span></div>
        <div class="kpi-sub">近1年平均收益 <b class="num ${clsVal(o.avg_1y_return)}">${fmtPct(o.avg_1y_return, 2, true)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>基金池平均夏普比率</span><span>A股样本 ${o.stock_count} 只</span></div>
        <div class="kpi-val num">${fmtNum(o.avg_sharpe, 2)}</div>
        <div class="kpi-sub">无风险利率基准：2.00%</div>
      </div>
    `;

    // Sector heat horizontal bars
    QCharts.drawHBarChart(
      $("chart-sector-heat"),
      o.sector_heat.map((s) => ({ label: s.sector, value: s.avg_3m }))
    );

    // Risk-return scatter
    QCharts.drawScatterChart($("chart-risk-scatter"), o.risk_return_scatter, (code) => openFundDrawer(code));

    // Watchlist preview
    const wl = await api("/api/watchlist");
    state.watchlist = new Set(wl.codes);
    if (!wl.items.length) {
      $("overview-watchlist").innerHTML = `<div class="muted" style="padding:18px;text-align:center;">暂无自选基金，在「智能选基」点击星标即可加入关注。</div>`;
    } else {
      $("overview-watchlist").innerHTML = `
        <table>
          <thead><tr><th>基金名称</th><th>类型 / 赛道</th><th class="r">最新净值</th><th class="r">日涨跌</th><th class="r">近1年</th><th class="r">夏普</th><th class="r">最大回撤</th><th class="r">操作</th></tr></thead>
          <tbody>
            ${wl.items.map((it) => `
              <tr class="clickable" onclick="window.App.openFundDrawer('${esc(it.code)}')">
                <td><b>${esc(it.name)}</b> <span class="code-tag">${esc(it.code)}</span></td>
                <td class="muted">${esc(it.type)} · ${esc(it.sector)}</td>
                <td class="r num">${fmtNum(it.latest_nav, 4)}</td>
                <td class="r num ${clsVal(it.daily_change)}">${fmtPct(it.daily_change, 2, true)}</td>
                <td class="r num ${clsVal(it.ret_1y)}">${fmtPct(it.ret_1y, 2, true)}</td>
                <td class="r num">${fmtNum(it.sharpe, 2)}</td>
                <td class="r num down">${fmtPct(it.max_drawdown, 2)}</td>
                <td class="r" onclick="event.stopPropagation()">
                  <button class="btn btn-sm" onclick="window.App.jumpToBacktest('${esc(it.code)}')">定投回测</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>`;
    }
  }

  // ---------------- PRESETS & OPTIONS ----------------
  async function loadPresets() {
    const p = await api("/api/presets");
    state.presets = p;

    $("fund-preset-bar").innerHTML = Object.entries(p.fund_presets).map(([k, v]) => `
      <button class="pill ${k === state.fundPreset ? "active" : ""}" data-preset="${k}" title="${esc(v.desc)}">${esc(v.name)}</button>
    `).join("");
    $("fund-preset-bar").querySelectorAll(".pill").forEach((btn) => {
      btn.onclick = () => {
        state.fundPreset = btn.dataset.preset;
        const w = p.fund_presets[state.fundPreset].weights;
        ["return", "efficiency", "risk", "momentum", "cost"].forEach((k) => {
          $("fw-" + k).value = w[k];
          $("fw-" + k + "-v").textContent = w[k];
        });
        $("fund-preset-bar").querySelectorAll(".pill").forEach((x) => x.classList.toggle("active", x === btn));
        runFundScreen();
      };
    });

    $("stock-preset-bar").innerHTML = Object.entries(p.stock_presets).map(([k, v]) => `
      <button class="pill ${k === state.stockPreset ? "active" : ""}" data-preset="${k}" title="${esc(v.desc)}">${esc(v.name)}</button>
    `).join("");
    $("stock-preset-bar").querySelectorAll(".pill").forEach((btn) => {
      btn.onclick = () => {
        state.stockPreset = btn.dataset.preset;
        $("stock-preset-bar").querySelectorAll(".pill").forEach((x) => x.classList.toggle("active", x === btn));
        runStockScreen();
      };
    });

    const fillSelect = (id, items) => {
      $(id).innerHTML = `<option value="全部">全部</option>` + items.map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join("");
    };
    fillSelect("f-type", p.fund_types);
    fillSelect("f-sector", p.fund_sectors);
    fillSelect("s-industry", p.stock_industries);
    fillSelect("s-board", p.stock_boards);
  }

  // ---------------- FUND SCREENER ----------------
  async function runFundScreen() {
    const weights = {
      return: Number($("fw-return").value),
      efficiency: Number($("fw-efficiency").value),
      risk: Number($("fw-risk").value),
      momentum: Number($("fw-momentum").value),
      cost: Number($("fw-cost").value),
    };
    const filters = {
      keyword: $("f-keyword").value.trim(),
      type: $("f-type").value,
      sector: $("f-sector").value,
      min_sharpe: $("f-min-sharpe").value !== "" ? Number($("f-min-sharpe").value) : null,
      max_mdd: $("f-max-mdd").value !== "" ? Number($("f-max-mdd").value) / 100 : null,
      max_fee: $("f-max-fee").value !== "" ? Number($("f-max-fee").value) / 100 : null,
    };
    const res = await api("/api/funds/screen", {
      method: "POST",
      body: JSON.stringify({ preset: state.fundPreset, weights, filters }),
    });
    state.fundList = res.items;
    populateBacktestFundSelect(res.items);
    renderFundsTable();
  }

  function populateBacktestFundSelect(items) {
    const sel = $("bt-code");
    const cur = sel.value || "005827";
    sel.innerHTML = items.map((f) => `<option value="${esc(f.code)}">${esc(f.code)} · ${esc(f.name)}</option>`).join("");
    if ([...sel.options].some((o) => o.value === cur)) sel.value = cur;
  }

  function getFundSortVal(f, key) {
    if (key === "score" || key === "rank" || key === "total_annual_fee" || key === "scale_yi") return f[key] ?? -999;
    return f.metrics?.[key] ?? -999;
  }

  function renderFundsTable() {
    const { key, dir } = state.fundSort;
    const rows = [...state.fundList].sort((a, b) => (getFundSortVal(a, key) - getFundSortVal(b, key)) * dir);
    const arrow = (k) => (key === k ? (dir < 0 ? " ↓" : " ↑") : "");

    if (!rows.length) {
      $("funds-table-wrap").innerHTML = `<div class="muted" style="padding:32px;text-align:center;">没有符合当前筛选条件的基金，请放宽条件重试。</div>`;
      return;
    }

    $("funds-table-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>对比</th>
            <th>自选</th>
            <th>基金名称 / 代码</th>
            <th>类型 / 赛道</th>
            <th class="r sortable" data-sort="score">量化评分${arrow("score")}</th>
            <th>信号</th>
            <th class="r sortable" data-sort="daily_change">日涨跌${arrow("daily_change")}</th>
            <th class="r sortable" data-sort="ret_3m">近3月${arrow("ret_3m")}</th>
            <th class="r sortable" data-sort="ret_1y">近1年${arrow("ret_1y")}</th>
            <th class="r sortable" data-sort="sharpe">夏普${arrow("sharpe")}</th>
            <th class="r sortable" data-sort="max_drawdown">最大回撤${arrow("max_drawdown")}</th>
            <th class="r sortable" data-sort="alpha">Alpha${arrow("alpha")}</th>
            <th class="r sortable" data-sort="total_annual_fee">管理+托管${arrow("total_annual_fee")}</th>
            <th class="r">操作</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map((f) => {
            const m = f.metrics;
            const checked = state.compareCodes.includes(f.code) ? "checked" : "";
            const starOn = f.in_watchlist ? "on" : "";
            return `
              <tr class="clickable" onclick="window.App.openFundDrawer('${esc(f.code)}')">
                <td class="num dim">${f.rank}</td>
                <td onclick="event.stopPropagation()"><input type="checkbox" ${checked} onchange="window.App.toggleCompare('${esc(f.code)}', this.checked)" /></td>
                <td onclick="event.stopPropagation()"><button class="star-btn ${starOn}" onclick="window.App.toggleWatch('${esc(f.code)}')">${f.in_watchlist ? "★" : "☆"}</button></td>
                <td><b>${esc(f.name)}</b><br/><span class="code-tag">${esc(f.code)}</span> <span class="dim" style="font-size:11px;">${esc(f.manager)} · ${fmtNum(f.scale_yi, 0)}亿</span></td>
                <td class="muted">${esc(f.type)}<br/><span style="font-size:11px;" class="dim">${esc(f.sector)}</span></td>
                <td class="r"><div class="score-bar"><div class="score-track"><div class="score-fill ${f.score >= 70 ? "high" : ""}" style="width:${f.score}%"></div></div><b class="num">${f.score.toFixed(1)}</b></div></td>
                <td><span class="signal-tag ${sigClass(f.signal)}">${esc(f.signal)}</span></td>
                <td class="r num ${clsVal(m.daily_change)}">${fmtPct(m.daily_change, 2, true)}</td>
                <td class="r num ${clsVal(m.ret_3m)}">${fmtPct(m.ret_3m, 1, true)}</td>
                <td class="r num ${clsVal(m.ret_1y)}">${fmtPct(m.ret_1y, 1, true)}</td>
                <td class="r num">${fmtNum(m.sharpe, 2)}</td>
                <td class="r num down">${fmtPct(m.max_drawdown, 1)}</td>
                <td class="r num ${clsVal(m.alpha)}">${fmtPct(m.alpha, 1, true)}</td>
                <td class="r num muted">${fmtPct(f.total_annual_fee, 2)}</td>
                <td class="r" onclick="event.stopPropagation()">
                  <button class="btn btn-sm" onclick="window.App.jumpToBacktest('${esc(f.code)}')">定投</button>
                </td>
              </tr>
            `;
          }).join("")}
        </tbody>
      </table>
    `;
    $("funds-table-wrap").querySelectorAll("th.sortable").forEach((th) => {
      th.onclick = () => {
        const k = th.dataset.sort;
        if (state.fundSort.key === k) state.fundSort.dir *= -1;
        else state.fundSort = { key: k, dir: -1 };
        renderFundsTable();
      };
    });
  }

  // ---------------- STOCK SCREENER ----------------
  async function runStockScreen() {
    const filters = {
      keyword: $("s-keyword").value.trim(),
      industry: $("s-industry").value,
      board: $("s-board").value,
      max_pe: $("s-max-pe").value !== "" ? Number($("s-max-pe").value) : null,
      min_roe: $("s-min-roe").value !== "" ? Number($("s-min-roe").value) : null,
      min_div: $("s-min-div").value !== "" ? Number($("s-min-div").value) : null,
    };
    const res = await api("/api/stocks/screen", {
      method: "POST",
      body: JSON.stringify({ preset: state.stockPreset, filters }),
    });
    state.stockList = res.items;
    renderStocksTable();
  }

  function renderStocksTable() {
    const { key, dir } = state.stockSort;
    const rows = [...state.stockList].sort((a, b) => ((a[key] ?? -999) - (b[key] ?? -999)) * dir);
    const arrow = (k) => (key === k ? (dir < 0 ? " ↓" : " ↑") : "");

    if (!rows.length) {
      $("stocks-table-wrap").innerHTML = `<div class="muted" style="padding:32px;text-align:center;">未找到符合条件的A股标的。</div>`;
      return;
    }

    $("stocks-table-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>股票 / 代码</th>
            <th>行业 / 板块</th>
            <th class="r sortable" data-sort="score">多因子得分${arrow("score")}</th>
            <th>信号</th>
            <th class="r sortable" data-sort="price">参考价${arrow("price")}</th>
            <th class="r sortable" data-sort="pe">PE${arrow("pe")}</th>
            <th class="r sortable" data-sort="pe_percentile">PE分位${arrow("pe_percentile")}</th>
            <th class="r sortable" data-sort="roe">ROE${arrow("roe")}</th>
            <th class="r sortable" data-sort="dividend_yield">股息率${arrow("dividend_yield")}</th>
            <th class="r sortable" data-sort="profit_growth">净利增速${arrow("profit_growth")}</th>
            <th class="r sortable" data-sort="ret_60d">60日动量${arrow("ret_60d")}</th>
            <th>MACD</th>
            <th class="r">以股选基</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map((s) => `
            <tr>
              <td class="num dim">${s.rank}</td>
              <td><b>${esc(s.name)}</b> <span class="code-tag">${esc(s.code)}</span></td>
              <td class="muted">${esc(s.industry)} · <span class="dim">${esc(s.board)}</span></td>
              <td class="r"><div class="score-bar"><div class="score-track"><div class="score-fill ${s.score >= 70 ? "high" : ""}" style="width:${s.score}%"></div></div><b class="num">${s.score.toFixed(1)}</b></div></td>
              <td><span class="signal-tag ${sigClass(s.signal)}">${esc(s.signal)}</span></td>
              <td class="r num">${fmtNum(s.price, 2)}</td>
              <td class="r num">${fmtNum(s.pe, 1)}</td>
              <td class="r num ${s.pe_percentile <= 30 ? "down" : s.pe_percentile >= 75 ? "up" : ""}">${s.pe_percentile}%</td>
              <td class="r num">${fmtNum(s.roe, 1)}%</td>
              <td class="r num">${fmtNum(s.dividend_yield, 2)}%</td>
              <td class="r num ${clsVal(s.profit_growth)}">${s.profit_growth > 0 ? "+" : ""}${fmtNum(s.profit_growth, 1)}%</td>
              <td class="r num ${clsVal(s.ret_60d)}">${fmtPct(s.ret_60d, 1, true)}</td>
              <td><span class="signal-tag ${s.macd_signal === "金叉" ? "sig-hot" : s.macd_signal === "多头" ? "sig-good" : "sig-neutral"}">${esc(s.macd_signal)}</span></td>
              <td class="r">
                <button class="btn btn-sm btn-primary" onclick="window.App.openStockFunds('${esc(s.code)}')">重仓基金 (${s.holding_fund_count})</button>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
    $("stocks-table-wrap").querySelectorAll("th.sortable").forEach((th) => {
      th.onclick = () => {
        const k = th.dataset.sort;
        if (state.stockSort.key === k) state.stockSort.dir *= -1;
        else state.stockSort = { key: k, dir: -1 };
        renderStocksTable();
      };
    });
  }

  function openStockFunds(code) {
    const s = state.stockList.find((x) => x.code === code);
    if (!s) return;
    const funds = s.holding_funds || [];
    $("stock-modal-content").innerHTML = `
      <div class="drawer-head">
        <div>
          <h3 style="margin:0;">以股选基：${esc(s.name)} <span class="code-tag">${esc(s.code)}</span></h3>
          <div class="muted" style="font-size:12px;margin-top:4px;">${esc(s.industry)} · ${esc(s.board)} · PE ${fmtNum(s.pe,1)} (分位${s.pe_percentile}%) · ROE ${fmtNum(s.roe,1)}% · 股息率 ${fmtNum(s.dividend_yield,2)}%</div>
        </div>
        <button class="btn btn-ghost btn-sm" onclick="window.App.closeModals()">✕</button>
      </div>
      ${funds.length ? `
        <table>
          <thead><tr><th>重仓该股的支付宝基金</th><th>类型</th><th class="r">持仓占比</th><th class="r">近1年收益</th><th class="r">夏普</th><th class="r">操作</th></tr></thead>
          <tbody>
            ${funds.map((f) => `
              <tr>
                <td><b>${esc(f.name)}</b> <span class="code-tag">${esc(f.code)}</span></td>
                <td class="muted">${esc(f.type)}</td>
                <td class="r num bold">${fmtPct(f.weight, 2)}</td>
                <td class="r num ${clsVal(f.ret_1y)}">${fmtPct(f.ret_1y, 2, true)}</td>
                <td class="r num">${fmtNum(f.sharpe, 2)}</td>
                <td class="r"><button class="btn btn-sm" onclick="window.App.closeModals();window.App.openFundDrawer('${esc(f.code)}')">详情</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      ` : `<div class="muted" style="padding:20px;text-align:center;">当前内置基金池前十大重仓未包含该股，可在「智能选基」输入更多基金代码载入。</div>`}
    `;
    $("stock-modal-bg").classList.add("open");
  }

  // ---------------- FUND DETAIL DRAWER ----------------
  async function openFundDrawer(code) {
    try {
      const f = await api(`/api/funds/${code}?days=504`);
      state.lastDrawerFund = f;
      const m = f.metrics;
      const t = m.technicals || {};
      const yrs = Object.entries(m.yearly_returns || {});

      $("fund-drawer-content").innerHTML = `
        <div class="drawer-head">
          <div>
            <h2 style="margin:0;font-size:18px;">${esc(f.name)} <span class="code-tag">${esc(f.code)}</span></h2>
            <div class="muted" style="font-size:12.2px;margin-top:4px;">${esc(f.company)} · 基金经理：${esc(f.manager)} · ${esc(f.type)} · ${esc(f.sector)} · 规模 ${fmtNum(f.scale_yi, 1)}亿</div>
          </div>
          <button class="btn btn-ghost" onclick="window.App.closeModals()">✕</button>
        </div>

        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
          <button class="btn btn-primary btn-sm" onclick="window.App.closeModals();window.App.jumpToBacktest('${esc(f.code)}')">⏳ 定投回测</button>
          <button class="btn btn-sm" onclick="window.App.openAddHoldingPrefill('${esc(f.code)}', ${m.latest_nav})">💼 加入我的持仓</button>
          <button class="btn btn-sm" onclick="window.App.toggleWatch('${esc(f.code)}', true)">${f.in_watchlist ? "★ 已自选" : "☆ 加自选"}</button>
          <button class="btn btn-sm" onclick="window.App.toggleCompare('${esc(f.code)}', !state.compareCodes.includes('${esc(f.code)}'))">⚖️ 加入对比</button>
        </div>

        <div class="metric-chips">
          <div class="chip"><div class="chip-k">最新净值 (${esc(m.end_date)})</div><div class="chip-v num">${fmtNum(m.latest_nav, 4)}</div></div>
          <div class="chip"><div class="chip-k">近1年收益</div><div class="chip-v num ${clsVal(m.ret_1y)}">${fmtPct(m.ret_1y, 2, true)}</div></div>
          <div class="chip"><div class="chip-k">年化收益 CAGR</div><div class="chip-v num ${clsVal(m.cagr)}">${fmtPct(m.cagr, 2, true)}</div></div>
          <div class="chip"><div class="chip-k">夏普 / 索提诺</div><div class="chip-v num">${fmtNum(m.sharpe, 2)} / ${fmtNum(m.sortino, 2)}</div></div>
          <div class="chip"><div class="chip-k">最大回撤</div><div class="chip-v num down">${fmtPct(m.max_drawdown, 2)}</div></div>
          <div class="chip"><div class="chip-k">卡玛 / 波动率</div><div class="chip-v num">${fmtNum(m.calmar, 2)} / ${fmtPct(m.annual_vol, 1)}</div></div>
          <div class="chip"><div class="chip-k">Alpha / Beta</div><div class="chip-v num"><span class="${clsVal(m.alpha)}">${fmtPct(m.alpha, 2, true)}</span> / ${fmtNum(m.beta, 2)}</div></div>
          <div class="chip"><div class="chip-k">日VaR95 / CVaR</div><div class="chip-v num">${fmtPct(m.var_95, 2)} / ${fmtPct(m.cvar_95, 2)}</div></div>
        </div>

        <div class="card">
          <div class="card-head">
            <h3 class="card-title">净值与均线/布林带走势</h3>
            <div class="legend-inline">
              <span><i class="leg-dot" style="background:#3b82f6"></i>净值</span>
              <span><i class="leg-dot" style="background:#f59e0b"></i>MA20</span>
              <span><i class="leg-dot" style="background:#ef4444"></i>MA60</span>
              <span><i class="leg-dot" style="background:#10b981"></i>布林下轨</span>
            </div>
          </div>
          <div class="chart-box" id="drawer-nav-chart"></div>
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-head"><h3 class="card-title">历史回撤水下曲线</h3><span class="card-sub">峰值 ${esc(m.dd_detail?.peak_date)} → 谷底 ${esc(m.dd_detail?.trough_date)}</span></div>
            <div class="chart-box short" id="drawer-dd-chart"></div>
          </div>
          <div class="card">
            <div class="card-head"><h3 class="card-title">技术指标诊断</h3><span class="signal-tag sig-good">${esc(t.trend_signal)}</span></div>
            <table style="font-size:12px;">
              <tbody>
                <tr><td class="muted">净值历史分位</td><td class="r num bold">${fmtNum(t.nav_percentile, 1)}%</td></tr>
                <tr><td class="muted">RSI(14)</td><td class="r num">${fmtNum(t.rsi14, 1)}</td></tr>
                <tr><td class="muted">MACD 信号</td><td class="r bold">${esc(t.macd_signal)}</td></tr>
                <tr><td class="muted">20日乖离率 BIAS</td><td class="r num ${clsVal(t.bias20)}">${fmtPct(t.bias20, 2, true)}</td></tr>
                <tr><td class="muted">60日乖离率 BIAS</td><td class="r num ${clsVal(t.bias60)}">${fmtPct(t.bias60, 2, true)}</td></tr>
                <tr><td class="muted">布林带位置</td><td class="r num">${t.bb_pos != null ? fmtPct(t.bb_pos, 0) : "-"}</td></tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="grid-2">
          <div class="card">
            <div class="card-head"><h3 class="card-title">分年度收益率</h3></div>
            <table>
              <thead><tr><th>年份</th><th class="r">收益率</th></tr></thead>
              <tbody>${yrs.map(([y, v]) => `<tr><td class="num">${y}</td><td class="r num bold ${clsVal(v)}">${fmtPct(v, 2, true)}</td></tr>`).join("")}</tbody>
            </table>
          </div>
          <div class="card">
            <div class="card-head"><h3 class="card-title">前十大重仓股</h3></div>
            ${f.top_holdings?.length ? `
              <table>
                <thead><tr><th>股票</th><th>行业</th><th class="r">占比</th></tr></thead>
                <tbody>${f.top_holdings.map((h) => `<tr><td><b>${esc(h.name)}</b> <span class="code-tag">${esc(h.code)}</span></td><td class="muted">${esc(h.industry)}</td><td class="r num">${fmtPct(h.weight, 2)}</td></tr>`).join("")}</tbody>
              </table>
            ` : `<div class="muted" style="padding:18px;text-align:center;">纯债/暂无重仓股数据</div>`}
          </div>
        </div>
      `;

      $("fund-drawer-bg").classList.add("open");
      requestAnimationFrame(() => {
        const s = f.series;
        QCharts.drawLineChart($("drawer-nav-chart"), {
          labels: s.dates,
          series: [
            { name: "净值", data: s.nav, color: "#3b82f6", width: 2.2 },
            { name: "MA20", data: s.ma20, color: "#f59e0b", width: 1.3 },
            { name: "MA60", data: s.ma60, color: "#ef4444", width: 1.3 },
            { name: "布林下轨", data: s.bb_lower, color: "#10b981", width: 1.1, dash: [4, 4] },
          ],
          yFormat: (v) => v.toFixed(3),
        });
        QCharts.drawLineChart($("drawer-dd-chart"), {
          labels: s.dates,
          series: [{ name: "回撤", data: s.drawdown, color: "#10b981", fill: "rgba(16,185,129,0.22)", width: 1.6 }],
          yFormat: (v) => (v * 100).toFixed(1) + "%",
          zeroLine: true,
        });
      });
    } catch (e) {
      toast(e.message, "err");
    }
  }

  // ---------------- DCA BACKTEST & FEES ----------------
  async function runDcaBacktest() {
    const payload = {
      code: $("bt-code").value || "005827",
      amount: Number($("bt-amount").value || 1000),
      freq: $("bt-freq").value,
      lookback_days: Number($("bt-days").value),
      share_class: $("bt-class").value,
      take_profit_pct: Number($("bt-tp").value || 25) / 100,
    };
    const res = await api("/api/backtest/dca", { method: "POST", body: JSON.stringify(payload) });
    if (res.error) { toast(res.error, "err"); return; }
    state.lastBt = res;

    const st = res.strategies;
    const rows = [
      ["普通定投", st.fixed_dca, "#3b82f6"],
      ["均线智能定投 (低估多投)", st.smart_ma_dca, "#ef4444"],
      [`止盈定投 (+${Math.round(res.take_profit_pct * 100)}%)`, st.tp_dca, "#f59e0b"],
      ["期初一次性买入", st.lump_sum, "#94a3b8"],
    ];

    $("bt-results").innerHTML = `
      <div class="muted" style="font-size:12px;margin-bottom:10px;">
        标的：<b>${esc(res.name)} (${esc(res.code)})</b> · 回测区间：${res.start_date} 至 ${res.end_date}（${res.trading_days} 个交易日） · 份额：${res.share_class}类 · 申购费率 ${fmtPct(res.effective_buy_fee, 2)} · 年服务费 ${fmtPct(res.annual_service_fee, 2)}
      </div>
      <div class="card" style="background:var(--bg-input);margin-bottom:12px;">
        <div class="card-head">
          <span class="card-title">累计资产曲线对比</span>
          <div class="legend-inline">
            <span><i class="leg-dot" style="background:#3b82f6"></i>普通定投</span>
            <span><i class="leg-dot" style="background:#ef4444"></i>智能均线定投</span>
            <span><i class="leg-dot" style="background:#f59e0b"></i>止盈定投</span>
            <span><i class="leg-dot" style="background:#94a3b8"></i>一次性买入</span>
            <span><i class="leg-dot" style="background:#10b981"></i>累计本金</span>
          </div>
        </div>
        <div class="chart-box tall" id="chart-bt-equity"></div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>策略</th><th class="r">累计投入</th><th class="r">期末总资产</th><th class="r">总盈亏</th><th class="r">累计收益率</th><th class="r">年化 XIRR</th><th class="r">最大收益回撤</th><th class="r">手续费</th><th class="r">交易/止盈</th></tr></thead>
          <tbody>
            ${rows.map(([label, d, color]) => `
              <tr>
                <td><i class="leg-dot" style="background:${color}"></i><b>${label}</b></td>
                <td class="r num">${fmtMoney(d.total_invested)}</td>
                <td class="r num bold">${fmtMoney(d.final_value)}</td>
                <td class="r num ${clsVal(d.profit)}">${d.profit >= 0 ? "+" : ""}${fmtMoney(d.profit)}</td>
                <td class="r num bold ${clsVal(d.total_return)}">${fmtPct(d.total_return, 2, true)}</td>
                <td class="r num ${clsVal(d.xirr)}">${fmtPct(d.xirr, 2, true)}</td>
                <td class="r num down">${fmtPct(d.max_profit_drawdown, 2)}</td>
                <td class="r num muted">${fmtMoney(d.total_fees)}</td>
                <td class="r num">${d.trades} 次 / ${d.tp_triggers || 0} 次</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
    drawBacktestChart();
  }

  function drawBacktestChart() {
    if (!state.lastBt || !$("chart-bt-equity")) return;
    const c = state.lastBt.chart;
    QCharts.drawLineChart($("chart-bt-equity"), {
      labels: c.dates,
      series: [
        { name: "普通定投", data: c.fixed_equity, color: "#3b82f6", width: 2 },
        { name: "智能定投", data: c.smart_equity, color: "#ef4444", width: 2.2 },
        { name: "止盈定投", data: c.tp_equity, color: "#f59e0b", width: 1.8 },
        { name: "一次性买入", data: c.lump_equity, color: "#94a3b8", width: 1.4, dash: [4, 3] },
        { name: "累计本金", data: c.fixed_invested, color: "#10b981", width: 1.4, dash: [2, 3] },
      ],
      yFormat: (v) => "¥" + (v >= 10000 ? (v / 10000).toFixed(1) + "万" : Math.round(v)),
    });
  }

  async function runFeeCompare() {
    const payload = {
      amount: Number($("fee-amount").value || 10000),
      a_purchase_orig: Number($("fee-a-orig").value || 1.5) / 100,
      alipay_discount: Number($("fee-discount").value || 0.1),
      c_sales_service_annual: Number($("fee-c-svc").value || 0.4) / 100,
    };
    const res = await api("/api/fees/compare", { method: "POST", body: JSON.stringify(payload) });
    state.lastFee = res;
    $("fee-results").innerHTML = `
      <div class="warn-item ok" style="margin-bottom:12px;">
        💡 结论：<b>${esc(res.recommendation)}</b>（A类实际申购费率 ${fmtPct(res.a_buy_rate, 2)}，C类年销售服务费 ${fmtPct(res.c_sales_service_annual, 2)}）
      </div>
      <div class="grid-21">
        <div class="chart-box" id="chart-fee-curve"></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>持有时长</th><th class="r">A类总费</th><th class="r">C类总费</th><th class="r">更划算</th></tr></thead>
            <tbody>
              ${res.summary.map((s) => `
                <tr>
                  <td><b>${s.label}</b></td>
                  <td class="r num">${fmtMoney(s.a_cost)} <span class="dim">(${fmtPct(s.a_pct,2)})</span></td>
                  <td class="r num">${fmtMoney(s.c_cost)} <span class="dim">(${fmtPct(s.c_pct,2)})</span></td>
                  <td class="r"><span class="signal-tag ${s.save_with === "A类" ? "sig-good" : "sig-safe"}">${s.save_with} 省${s.diff.toFixed(0)}元</span></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    drawFeeChart();
  }

  function drawFeeChart() {
    if (!state.lastFee || !$("chart-fee-curve")) return;
    const curve = state.lastFee.curve;
    QCharts.drawLineChart($("chart-fee-curve"), {
      labels: curve.map((p) => p.day + "天"),
      series: [
        { name: "A类总费用(元)", data: curve.map((p) => p.a_cost), color: "#3b82f6", width: 2.2 },
        { name: "C类总费用(元)", data: curve.map((p) => p.c_cost), color: "#ef4444", width: 2.2 },
      ],
      yFormat: (v) => "¥" + v.toFixed(0),
    });
  }

  // ---------------- LOCAL STORAGE AUTO-BACKUP (survives Render free-tier resets) ----------------
  const BACKUP_KEY = "alipay_quant_state_v1";

  function readLocalBackup() {
    try {
      const raw = localStorage.getItem(BACKUP_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (_) { return null; }
  }

  function saveLocalBackup(patch = {}) {
    try {
      const cur = readLocalBackup() || {};
      const next = { ...cur, ...patch, updated_at: new Date().toISOString() };
      localStorage.setItem(BACKUP_KEY, JSON.stringify(next));
    } catch (_) {}
  }

  async function syncBackupOnInit() {
    try {
      const port = await api("/api/portfolio");
      const backup = readLocalBackup();
      if (port.is_default_holdings && backup && Array.isArray(backup.holdings) && backup.holdings.length > 0) {
        const restored = await api("/api/sync/restore", {
          method: "POST",
          body: JSON.stringify({
            holdings: backup.holdings,
            watchlist: backup.watchlist,
            custom_news: backup.custom_news,
            prefs: backup.prefs,
          }),
        });
        state.portfolio = restored;
        toast(`已自动恢复你手机/浏览器保存的 ${restored.restored_count} 只持仓（云端重启不丢失）`, "ok");
      } else if (!port.is_default_holdings && Array.isArray(port.raw_holdings)) {
        saveLocalBackup({ holdings: port.raw_holdings });
      }
    } catch (_) {}
  }

  // ---------------- PORTFOLIO ----------------
  async function loadPortfolio() {
    state.portfolio = await api("/api/portfolio");
    if (!state.portfolio.is_default_holdings && Array.isArray(state.portfolio.raw_holdings)) {
      saveLocalBackup({ holdings: state.portfolio.raw_holdings });
    }
    renderPortfolio();
  }

  function renderPortfolio() {
    const p = state.portfolio;
    if (!p) return;
    const s = p.summary;
    const pm = p.metrics || {};

    $("port-kpis").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label"><span>持仓总市值</span><span>${s.fund_count} 只基金</span></div>
        <div class="kpi-val num">${fmtMoney(s.total_value)}</div>
        <div class="kpi-sub">预估日盈亏 <b class="num ${clsVal(s.daily_est_pnl)}">${s.daily_est_pnl >= 0 ? "+" : ""}${fmtMoney(s.daily_est_pnl)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>累计持有收益</span><span>收益率</span></div>
        <div class="kpi-val num ${clsVal(s.total_pnl)}">${s.total_pnl >= 0 ? "+" : ""}${fmtMoney(s.total_pnl)}</div>
        <div class="kpi-sub"><b class="num ${clsVal(s.total_pnl_pct)}">${fmtPct(s.total_pnl_pct, 2, true)}</b> (成本 ${fmtMoney(s.total_cost)})</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>组合夏普 / 波动率</span><span>Alpha vs 沪深300</span></div>
        <div class="kpi-val num">${fmtNum(pm.sharpe, 2)} <span class="dim" style="font-size:14px;">/ ${fmtPct(pm.annual_vol, 1)}</span></div>
        <div class="kpi-sub">最大回撤 <b class="num down">${fmtPct(pm.max_drawdown, 2)}</b> · Alpha <b class="num ${clsVal(pm.alpha)}">${fmtPct(pm.alpha, 2, true)}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>年化隐性费率损耗</span><span>管理+托管+C类服务</span></div>
        <div class="kpi-val num">${fmtMoney(s.annual_fee_drag)}</div>
        <div class="kpi-sub">加权综合年费率 <b class="num">${fmtPct(s.weighted_fee_rate, 2)}</b></div>
      </div>
    `;

    $("port-warnings").innerHTML = (p.warnings || []).map((w) => {
      const ok = w.includes("较健康");
      return `<div class="warn-item ${ok ? "ok" : ""}">${ok ? "✅ " : "⚠️ "}${esc(w)}</div>`;
    }).join("");

    if (p.empty) {
      $("port-holdings-table").innerHTML = `<div class="muted" style="padding:26px;text-align:center;">暂无持仓</div>`;
      $("port-lookthrough").innerHTML = "";
      $("port-opt-table").innerHTML = "";
      return;
    }

    QCharts.drawLineChart($("chart-port-curve"), {
      labels: p.curve.dates,
      series: [
        { name: "当前组合(归一)", data: p.curve.portfolio, color: "#3b82f6", width: 2.2 },
        { name: "沪深300(归一)", data: p.curve.benchmark, color: "#94a3b8", width: 1.5, dash: [4, 4] },
      ],
      yFormat: (v) => v.toFixed(2),
    });
    QCharts.drawDonut($("chart-port-donut"), p.allocation_by_sector);
    QCharts.drawHeatmap($("chart-port-corr"), p.correlation);

    $("port-holdings-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>基金 / 份额</th>
            <th class="r">市值 / 占比</th>
            <th class="r">收益 / 收益率</th>
            <th class="r">持有天数</th>
            <th class="r">风险贡献</th>
            <th class="r">风险平价目标</th>
            <th class="r">最大夏普目标</th>
            <th class="r">操作</th>
          </tr>
        </thead>
        <tbody>
          ${p.holdings.map((h) => `
            <tr>
              <td class="clickable" onclick="window.App.openFundDrawer('${esc(h.code)}')">
                <b>${esc(h.name)}</b> <span class="signal-tag sig-neutral">${h.share_class}类</span><br/>
                <span class="code-tag">${esc(h.code)}</span> <span class="dim" style="font-size:11px;">${fmtNum(h.shares,0)}份 · 成本${fmtNum(h.cost_nav,4)}</span>
              </td>
              <td class="r num"><b>${fmtMoney(h.market_value)}</b><br/><span class="muted">${fmtPct(h.weight, 1)}</span></td>
              <td class="r num ${clsVal(h.pnl)}"><b>${h.pnl >= 0 ? "+" : ""}${fmtMoney(h.pnl)}</b><br/>${fmtPct(h.pnl_pct, 2, true)}</td>
              <td class="r num ${h.hold_days < 7 ? "up bold" : ""}">${h.hold_days} 天</td>
              <td class="r num">${h.risk_contrib != null ? fmtPct(h.risk_contrib, 1) : "-"}</td>
              <td class="r num">${h.rp_target_weight != null ? `${fmtPct(h.rp_target_weight, 1)}<br/><span class="${h.rp_delta_amount >= 0 ? "up" : "down"}" style="font-size:11px;">${h.rp_delta_amount >= 0 ? "加仓 " : "减仓 "}${Math.abs(Math.round(h.rp_delta_amount))}</span>` : "-"}</td>
              <td class="r num">${h.ms_target_weight != null ? `${fmtPct(h.ms_target_weight, 1)}<br/><span class="${h.ms_delta_amount >= 0 ? "up" : "down"}" style="font-size:11px;">${h.ms_delta_amount >= 0 ? "加仓 " : "减仓 "}${Math.abs(Math.round(h.ms_delta_amount))}</span>` : "-"}</td>
              <td class="r">
                <button class="btn btn-sm" onclick="window.App.editHolding('${esc(h.code)}')">编辑</button>
                <button class="btn btn-sm btn-danger" onclick="window.App.deleteHolding('${esc(h.code)}')">删除</button>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    $("port-lookthrough").innerHTML = p.lookthrough_stocks.length ? `
      <table>
        <thead><tr><th>底层A股</th><th>行业</th><th class="r">穿透占比</th><th class="r">折合金额</th><th>来源基金</th></tr></thead>
        <tbody>
          ${p.lookthrough_stocks.slice(0, 10).map((st) => `
            <tr>
              <td><b>${esc(st.name)}</b> <span class="code-tag">${esc(st.code)}</span></td>
              <td class="muted">${esc(st.industry)}</td>
              <td class="r num bold ${st.weight >= 0.08 ? "up" : ""}">${fmtPct(st.weight, 2)}</td>
              <td class="r num">${fmtMoney(st.value)}</td>
              <td class="dim" style="font-size:11px;">${st.sources.map((x) => `${x.fund_name.slice(0, 6)}(${(x.contrib * 100).toFixed(1)}%)`).join("、")}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    ` : `<div class="muted" style="padding:22px;text-align:center;">暂无穿透股票数据</div>`;

    const opt = p.optimization || {};
    const optRows = [
      ["当前持仓", opt.current],
      ["等权重组合", opt.equal],
      ["最小波动 (Min-Var)", opt.min_var],
      ["风险平价 (Risk Parity)", opt.risk_parity],
      ["最大夏普 (Max Sharpe)", opt.max_sharpe],
    ].filter((x) => x[1]);

    $("port-opt-table").innerHTML = `
      <table>
        <thead><tr><th>配置方案</th><th class="r">预期年化收益(历史)</th><th class="r">年化波动率</th><th class="r">夏普比率</th><th>权重分布 (${p.holdings.map((h) => h.code).join(" / ")})</th></tr></thead>
        <tbody>
          ${optRows.map(([name, d]) => `
            <tr>
              <td><b>${name}</b></td>
              <td class="r num ${clsVal(d.ret)}">${fmtPct(d.ret, 2, true)}</td>
              <td class="r num">${fmtPct(d.vol, 2)}</td>
              <td class="r num bold">${fmtNum(d.sharpe, 2)}</td>
              <td class="num muted">${d.weights.map((w) => (w * 100).toFixed(1) + "%").join(" / ")}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  // ---------------- COMPARE ----------------
  async function loadCompare() {
    updateCompareBadge();
    $("cmp-chips").innerHTML = state.compareCodes.map((c) => `
      <span class="pill active">${esc(c)} <span style="cursor:pointer;margin-left:5px;" onclick="window.App.toggleCompare('${esc(c)}', false)">✕</span></span>
    `).join("") || `<span class="muted">请从「智能选基」勾选至少 2 只基金进行对比。</span>`;

    if (state.compareCodes.length < 2) {
      $("cmp-content").innerHTML = `<div class="muted" style="padding:36px;text-align:center;">当前已选 ${state.compareCodes.length} 只基金，请至少勾选 2 只（最多 5 只）进行横向对比。</div>`;
      return;
    }
    const res = await api("/api/funds/compare", {
      method: "POST",
      body: JSON.stringify({ codes: state.compareCodes, days: Number($("cmp-days").value || 504) }),
    });
    state.lastCompare = res;

    $("cmp-content").innerHTML = `
      <div class="grid-21">
        <div class="card" style="background:var(--bg-input);">
          <div class="card-head">
            <h3 class="card-title">归一化净值走势 (起点=1.00)</h3>
            <div class="legend-inline">${res.summary.map((s, i) => `<span><i class="leg-dot" style="background:${QCharts.PALETTE[i]}"></i>${esc(s.name.slice(0, 8))}</span>`).join("")}</div>
          </div>
          <div class="chart-box tall" id="chart-cmp-lines"></div>
        </div>
        <div class="card" style="background:var(--bg-input);">
          <div class="card-head"><h3 class="card-title">相关性矩阵</h3></div>
          <div class="chart-box tall" id="chart-cmp-corr"></div>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>基金</th><th class="r">近3月</th><th class="r">近1年</th><th class="r">CAGR</th><th class="r">年化波动</th><th class="r">最大回撤</th><th class="r">夏普</th><th class="r">卡玛</th><th class="r">Alpha</th><th class="r">Beta</th></tr></thead>
          <tbody>
            ${res.summary.map((s, i) => {
              const m = s.metrics;
              return `
                <tr>
                  <td><i class="leg-dot" style="background:${QCharts.PALETTE[i]}"></i><b>${esc(s.name)}</b> <span class="code-tag">${esc(s.code)}</span></td>
                  <td class="r num ${clsVal(m.ret_3m)}">${fmtPct(m.ret_3m, 1, true)}</td>
                  <td class="r num ${clsVal(m.ret_1y)}">${fmtPct(m.ret_1y, 1, true)}</td>
                  <td class="r num ${clsVal(m.cagr)}">${fmtPct(m.cagr, 2, true)}</td>
                  <td class="r num">${fmtPct(m.annual_vol, 2)}</td>
                  <td class="r num down">${fmtPct(m.max_drawdown, 2)}</td>
                  <td class="r num bold">${fmtNum(m.sharpe, 2)}</td>
                  <td class="r num">${fmtNum(m.calmar, 2)}</td>
                  <td class="r num ${clsVal(m.alpha)}">${fmtPct(m.alpha, 2, true)}</td>
                  <td class="r num">${fmtNum(m.beta, 2)}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
    `;

    QCharts.drawLineChart($("chart-cmp-lines"), {
      labels: res.dates,
      series: res.summary.map((s, i) => ({
        name: s.name.slice(0, 8),
        data: res.curves[s.code],
        color: QCharts.PALETTE[i],
        width: 2.1,
      })),
      yFormat: (v) => v.toFixed(2),
    });
    QCharts.drawHeatmap($("chart-cmp-corr"), res.correlation);
  }

  // ---------------- DAILY ADVISOR & NEWS ----------------
  async function loadAdvisor() {
    const rep = await api("/api/advisor/daily");
    state.lastAdvisor = rep;
    renderAdvisor(rep);
  }

  function renderAdvisor(rep) {
    const srcMap = { live: "实时财经快讯", cache: "本地缓存快讯", demo: "示例财经快讯" };
    $("adv-news-badge").textContent = `消息源：${srcMap[rep.news_source] || rep.news_source} · 更新于 ${rep.news_updated || rep.generated_at} · 风险偏好：${rep.risk_profile === "conservative" ? "稳健保守" : rep.risk_profile === "aggressive" ? "积极进取" : "均衡配置"} · 止盈线 +${Math.round((rep.take_profit_pct || 0.15) * 100)}%`;

    const c = rep.action_counts || { add: 0, reduce: 0, hold: 0 };
    $("adv-kpis").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label"><span>今日市场消息情绪</span><span>${esc(rep.date)}</span></div>
        <div class="kpi-val" style="font-size:20px;">${esc(rep.market_mood)}</div>
        <div class="kpi-sub">共纳入 ${(rep.news?.count || 0)} 条快讯（含 ${rep.news?.custom_count || 0} 条手动）</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>建议减仓 / 精简</span><span>控风险·止盈</span></div>
        <div class="kpi-val num down">${c.reduce} 只</div>
        <div class="kpi-sub">优先关注高风险贡献与超上限持仓</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>建议加仓 / 平衡</span><span>低估·压舱</span></div>
        <div class="kpi-val num up">${c.add} 只</div>
        <div class="kpi-sub">参考每日预算 ¥${Math.round(rep.daily_budget || 100)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>持有观望 / 定投</span><span>纪律不动</span></div>
        <div class="kpi-val num">${c.hold} 只</div>
        <div class="kpi-sub">含 &lt;7 天惩罚费保护锁仓</div>
      </div>
    `;

    if (rep.daily_plan && rep.daily_plan.length) {
      $("adv-plan-card").style.display = "block";
      $("adv-generated-at").textContent = `生成时间：${rep.generated_at}`;
      $("adv-plan-list").innerHTML =
        `<div class="warn-item ok">📋 ${esc(rep.overall_summary)}</div>` +
        rep.daily_plan.map((p) => `<div class="warn-item">👉 ${esc(p)}</div>`).join("");
    } else {
      $("adv-plan-card").style.display = "none";
    }

    $("adv-cards").innerHTML = (rep.actions || []).map((a) => {
      const badgeCls = a.action_type === "add" ? "sig-hot" : a.action_type === "reduce" ? "sig-safe" : "sig-neutral";
      const deltaTxt = a.suggested_delta > 0 ? `参考加仓 +¥${Math.round(a.suggested_delta)}` : a.suggested_delta < 0 ? `参考减仓 -¥${Math.round(Math.abs(a.suggested_delta))}` : "今日不动";
      const sb = a.score_breakdown || {};
      return `
        <div class="advice-card ${a.action_type}">
          <div class="advice-head">
            <div>
              <b class="clickable" onclick="window.App.openFundDrawer('${esc(a.code)}')">${esc(a.name)}</b>
              <span class="signal-tag sig-neutral">${esc(a.share_class)}类</span><br/>
              <span class="code-tag">${esc(a.code)}</span>
              <span class="dim" style="font-size:11px;">${esc(a.sector)} · 占比 ${(a.weight * 100).toFixed(1)}% · 风险贡献 ${(a.risk_contrib * 100).toFixed(1)}% · 浮盈 <span class="${clsVal(a.pnl_pct)}">${fmtPct(a.pnl_pct, 1, true)}</span></span>
            </div>
            <div style="text-align:right;flex-shrink:0;">
              <span class="signal-tag ${badgeCls}">${esc(a.action)}</span><br/>
              <span class="num bold" style="font-size:12px;">${deltaTxt}</span>
            </div>
          </div>
          <div class="score-pills">
            <span class="score-pill">量化分 <b class="${clsVal(sb.quant)}">${sb.quant >= 0 ? "+" : ""}${sb.quant}</b></span>
            <span class="score-pill">仓位风控 <b class="${clsVal(sb.risk)}">${sb.risk >= 0 ? "+" : ""}${sb.risk}</b></span>
            <span class="score-pill">消息情绪 <b class="${clsVal(sb.news)}">${sb.news >= 0 ? "+" : ""}${sb.news}</b> (${esc(a.news_sentiment)})</span>
            <span class="score-pill">总分 <b>${a.total_score >= 0 ? "+" : ""}${a.total_score}</b></span>
          </div>
          <div class="advice-bullets">
            ${(a.quant_reasons || []).map((r) => `<div><b>量化：</b>${esc(r)}</div>`).join("")}
            ${(a.news_reasons || []).map((r) => `<div><b>消息：</b>${esc(r)}</div>`).join("")}
            ${(a.risk_notes || []).map((r) => `<div style="color:var(--warn);"><b>风控：</b>${esc(r)}</div>`).join("")}
          </div>
        </div>
      `;
    }).join("") || `<div class="muted" style="padding:24px;text-align:center;">暂无持仓，请先上传截图或添加持仓。</div>`;

    const newsItems = rep.news?.items || [];
    $("adv-news-list").innerHTML = newsItems.map((it, idx) => {
      const sCls = it.sentiment === "利好" || it.sentiment === "偏多" ? "sig-hot" : it.sentiment === "利空" || it.sentiment === "偏空" ? "sig-safe" : "sig-neutral";
      const isCustom = it.source === "手动录入";
      return `
        <div class="news-item">
          <div style="font-size:12.6px;font-weight:500;">
            ${it.url ? `<a href="${esc(it.url)}" target="_blank" style="color:var(--text);text-decoration:none;">${esc(it.title)}</a>` : esc(it.title)}
          </div>
          ${it.summary ? `<div class="dim" style="font-size:11.6px;margin-top:2px;">${esc(it.summary)}</div>` : ""}
          <div class="news-meta">
            <span class="signal-tag ${sCls}">${esc(it.sentiment)}</span>
            ${(it.sectors || []).map((sc) => `<span class="code-tag">${esc(sc)}</span>`).join("")}
            <span>${esc(it.source)} · ${esc(it.time)}</span>
            ${isCustom ? `<button class="btn btn-ghost btn-sm" style="margin-left:auto;color:var(--up);" onclick="window.App.deleteCustomNews(${idx})">删除</button>` : ""}
          </div>
        </div>
      `;
    }).join("");

    const hist = rep.history || [];
    $("adv-history").innerHTML = hist.length ? `
      <table>
        <thead><tr><th>日期</th><th>情绪</th><th class="r">减/加/持</th><th>重点动作</th></tr></thead>
        <tbody>
          ${hist.map((h) => `
            <tr>
              <td class="num">${esc(h.date)}</td>
              <td>${esc(h.market_mood)}</td>
              <td class="r num">${h.action_counts?.reduce || 0}/${h.action_counts?.add || 0}/${h.action_counts?.hold || 0}</td>
              <td class="muted" style="font-size:11.2px;white-space:normal;">${(h.highlights || []).map((x) => `${esc(x.name)}:${esc(x.action)}`).join("，") || "持有不动"}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    ` : `<div class="muted">暂无历史记录</div>`;
  }

  async function deleteCustomNews(idx) {
    await api("/api/news/custom", { method: "POST", body: JSON.stringify({ action: "delete", index: idx }) });
    if (state.view === "news") await loadNewsPage();
    else await loadAdvisor();
  }

  // ---------------- STANDALONE NEWS FLASH PAGE ----------------
  async function loadNewsPage(refresh = false) {
    const data = refresh
      ? await api("/api/news/refresh", { method: "POST", body: "{}" })
      : await api("/api/news");
    state.lastNews = data;
    if (refresh && data.message) toast(data.message, data.source === "live" ? "ok" : "info");
    renderNewsPage();
  }

  function renderNewsPage() {
    const data = state.lastNews;
    if (!data) return;
    const srcMap = { live: "实时公开快讯", cache: "本地缓存快讯", demo: "示例快讯" };
    $("news-page-badge").textContent = `${srcMap[data.source] || data.source} · 更新于 ${data.last_updated || ""}` + (data.message ? ` · ${data.message}` : "");

    const items = data.items || [];
    const bullCnt = items.filter((x) => x.sentiment === "利好" || x.sentiment === "偏多").length;
    const bearCnt = items.filter((x) => x.sentiment === "利空" || x.sentiment === "偏空").length;
    const neutCnt = items.length - bullCnt - bearCnt;

    $("news-page-kpis").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label"><span>快讯总数</span><span>含手动 ${data.custom_count || 0}</span></div>
        <div class="kpi-val num">${items.length} 条</div>
        <div class="kpi-sub">新浪7×24 + 东方财富</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>利好 / 偏多</span><span>偏暖</span></div>
        <div class="kpi-val num up">${bullCnt} 条</div>
        <div class="kpi-sub">情绪偏积极</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>偏空 / 利空</span><span>注意</span></div>
        <div class="kpi-val num down">${bearCnt} 条</div>
        <div class="kpi-sub">留意波动风险</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"><span>中性资讯</span><span>宏观/常规</span></div>
        <div class="kpi-val num">${neutCnt} 条</div>
        <div class="kpi-sub">保持跟踪</div>
      </div>
    `;

    // Sector sentiment pills
    const secEntries = Object.entries(data.sector_summary || {}).sort((a, b) => b[1].count - a[1].count);
    $("news-sector-pills").innerHTML =
      `<button class="pill ${state.newsSector === "全部" ? "active" : ""}" data-sec="全部">全部 (${items.length})</button>` +
      secEntries.map(([sec, s]) => {
        const icon = s.label === "利好" || s.label === "偏多" ? "▲" : s.label === "利空" || s.label === "偏空" ? "▼" : "•";
        const cls = s.label === "利好" || s.label === "偏多" ? "up" : s.label === "利空" || s.label === "偏空" ? "down" : "dim";
        return `<button class="pill ${state.newsSector === sec ? "active" : ""}" data-sec="${esc(sec)}">${esc(sec)} <span class="${cls}">${icon}</span> (${s.count})</button>`;
      }).join("");
    $("news-sector-pills").querySelectorAll(".pill").forEach((btn) => {
      btn.onclick = () => {
        state.newsSector = btn.dataset.sec;
        renderNewsPage();
      };
    });

    // Apply filters
    const kw = ($("news-search")?.value || "").trim().toLowerCase();
    const sentF = $("news-sent-filter")?.value || "全部";
    const filtered = items.filter((it) => {
      if (state.newsSector !== "全部" && !(it.sectors || []).includes(state.newsSector)) return false;
      if (sentF === "bull" && !(it.sentiment === "利好" || it.sentiment === "偏多")) return false;
      if (sentF === "bear" && !(it.sentiment === "利空" || it.sentiment === "偏空")) return false;
      if (sentF === "neutral" && it.sentiment !== "中性") return false;
      if (kw && !`${it.title} ${it.summary} ${(it.sectors || []).join(" ")}`.toLowerCase().includes(kw)) return false;
      return true;
    });

    $("news-filtered-count").textContent = `(当前展示 ${filtered.length} / ${items.length} 条)`;
    $("news-full-list").innerHTML = filtered.length ? filtered.map((it) => {
      const origIdx = items.indexOf(it);
      const isBull = it.sentiment === "利好" || it.sentiment === "偏多";
      const isBear = it.sentiment === "利空" || it.sentiment === "偏空";
      const isCustom = it.source === "手动录入";
      const sCls = isBull ? "sig-hot" : isBear ? "sig-safe" : "sig-neutral";
      const cardCls = isCustom ? "custom" : isBull ? "bull" : isBear ? "bear" : "";
      return `
        <div class="news-item ${cardCls}">
          <div class="news-title">
            ${it.url ? `<a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.title)}</a>` : esc(it.title)}
          </div>
          ${it.summary ? `<div class="dim" style="font-size:12px;margin-top:4px;line-height:1.45;">${esc(it.summary)}</div>` : ""}
          <div class="news-meta">
            <span class="signal-tag ${sCls}">${esc(it.sentiment)}</span>
            ${(it.sectors || []).map((sc) => `<span class="code-tag">${esc(sc)}</span>`).join("")}
            <span>${esc(it.source)}</span>
            <span class="num">${esc(it.time || "")}</span>
            ${isCustom ? `<button class="btn btn-ghost btn-sm" style="margin-left:auto;color:var(--up);" onclick="window.App.deleteCustomNews(${origIdx})">删除</button>` : ""}
          </div>
        </div>
      `;
    }).join("") : `<div class="muted" style="padding:28px;text-align:center;">没有符合筛选条件的快讯。</div>`;
  }

  // ---------------- SCREENSHOT UPLOAD & OCR ----------------
  function openScreenshotModal() {
    $("ss-modal-bg").classList.add("open");
  }

  function compressImageToDataUrl(file, maxWidth = 900, quality = 0.8) {
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = (e) => {
        const img = new Image();
        img.onload = () => {
          const scale = img.width > maxWidth ? maxWidth / img.width : 1;
          const cw = Math.round(img.width * scale);
          const ch = Math.round(img.height * scale);
          const canvas = document.createElement("canvas");
          canvas.width = cw;
          canvas.height = ch;
          const ctx = canvas.getContext("2d");
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(0, 0, cw, ch);
          ctx.drawImage(img, 0, 0, cw, ch);
          resolve(canvas.toDataURL("image/jpeg", quality));
        };
        img.onerror = () => resolve(e.target.result);
        img.src = e.target.result;
      };
      reader.onerror = () => resolve("");
      reader.readAsDataURL(file);
    });
  }

  function handleScreenshotFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) => f.type.startsWith("image/")).slice(0, 5);
    if (!files.length) return;
    state.ssImages = [];
    $("ss-thumbs").innerHTML = "";
    $("ss-preview-wrap").innerHTML = "";
    $("btn-ss-apply-merge").disabled = true;
    $("btn-ss-apply-replace").disabled = true;
    $("btn-ss-parse").disabled = true;
    $("ss-status").textContent = `正在压缩优化 ${files.length} 张截图...`;

    Promise.all(files.map((f) => compressImageToDataUrl(f, 900, 0.8))).then((urls) => {
      state.ssImages = urls.filter(Boolean);
      state.ssImages.forEach((dataUrl) => {
        const img = document.createElement("img");
        img.src = dataUrl;
        $("ss-thumbs").appendChild(img);
      });
      $("btn-ss-parse").disabled = !state.ssImages.length;
      $("ss-status").textContent = `已准备 ${state.ssImages.length} 张截图（已自动压缩加速），点击「开始识别截图」`;
    });
  }

  function renderSsPreviewTable() {
    if (!state.ssParsed.length) {
      $("ss-preview-wrap").innerHTML = `<div class="muted" style="padding:16px;text-align:center;">未识别到持仓基金，请确认图片清晰度后重试或手动录入。</div>`;
      $("btn-ss-apply-merge").disabled = true;
      $("btn-ss-apply-replace").disabled = true;
      return;
    }
    $("btn-ss-apply-merge").disabled = false;
    $("btn-ss-apply-replace").disabled = false;
    $("ss-preview-wrap").innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>识别名称</th><th>基金代码(6位)</th><th>份额</th><th>持有金额(元)</th><th>持有收益(元)</th><th>持有天数</th><th></th></tr></thead>
          <tbody>
            ${state.ssParsed.map((it, idx) => `
              <tr>
                <td><div style="font-size:12px;"><b>${esc(it.name || it.raw_name)}</b></div><div class="dim" style="font-size:10.5px;">原文: ${esc(it.raw_name)}${it.is_dca ? " · 定投" : ""} · 置信度${Math.round((it.confidence||0)*100)}%</div></td>
                <td><input class="input num" style="width:82px;" value="${esc(it.code)}" onchange="window.App.updateSsRow(${idx}, 'code', this.value)" /></td>
                <td><select class="select" style="width:62px;" onchange="window.App.updateSsRow(${idx}, 'share_class', this.value)"><option value="A" ${it.share_class==="A"?"selected":""}>A</option><option value="C" ${it.share_class==="C"?"selected":""}>C</option></select></td>
                <td><input class="input num" type="number" step="0.01" style="width:94px;" value="${it.amount}" onchange="window.App.updateSsRow(${idx}, 'amount', Number(this.value))" /></td>
                <td><input class="input num" type="number" step="0.01" style="width:86px;" value="${it.holding_pnl}" onchange="window.App.updateSsRow(${idx}, 'holding_pnl', Number(this.value))" /></td>
                <td><input class="input num" type="number" style="width:68px;" value="${it.hold_days}" onchange="window.App.updateSsRow(${idx}, 'hold_days', Number(this.value))" /></td>
                <td><button class="btn btn-sm btn-danger" onclick="window.App.removeSsRow(${idx})">删</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function updateSsRow(idx, field, val) {
    if (state.ssParsed[idx]) state.ssParsed[idx][field] = val;
  }
  function removeSsRow(idx) {
    state.ssParsed.splice(idx, 1);
    renderSsPreviewTable();
  }

  async function applyParsedHoldings(mode) {
    try {
      const valid = state.ssParsed.filter((r) => /^\d{6}$/.test(String(r.code || "").trim()) && r.amount > 0);
      if (!valid.length) { toast("请确保至少有一行填有有效的 6 位基金代码与金额", "err"); return; }
      const res = await api("/api/portfolio/apply-parsed", {
        method: "POST",
        body: JSON.stringify({ items: valid, mode }),
      });
      state.portfolio = res;
      if (Array.isArray(res.raw_holdings)) saveLocalBackup({ holdings: res.raw_holdings });
      closeModals();
      toast(`已${mode === "replace" ? "覆盖" : "合并"}导入 ${res.imported_count} 只持仓基金！`, "ok");
      if (state.view === "advisor") await loadAdvisor();
      else { await switchView("portfolio"); renderPortfolio(); }
    } catch (e) {
      toast("导入失败：" + e.message, "err");
    }
  }

  async function openSettingsModal() {
    const cfg = await api("/api/settings");
    $("set-budget").value = cfg.daily_budget || 100;
    $("set-tp").value = Math.round((cfg.take_profit_pct || 0.15) * 100);
    $("set-risk").value = cfg.risk_profile || "balanced";
    $("set-provider").value = cfg.vision_provider || "local_ocr";
    $("set-apikey").value = "";
    $("set-apikey").placeholder = cfg.has_vision_api_key ? `已配置 (${cfg.vision_api_key})，留空不修改` : "留空表示不修改；本机 OCR 无需填写";
    $("set-baseurl").value = cfg.vision_base_url || "";
    $("set-model").value = cfg.vision_model || "";
    $("settings-modal-bg").classList.add("open");
  }

  // ---------------- ACTIONS ----------------
  function toggleCompare(code, checked) {
    if (checked) {
      if (!state.compareCodes.includes(code)) {
        if (state.compareCodes.length >= 5) {
          toast("最多支持同时对比 5 只基金", "err");
          renderFundsTable();
          return;
        }
        state.compareCodes.push(code);
      }
    } else {
      state.compareCodes = state.compareCodes.filter((c) => c !== code);
    }
    updateCompareBadge();
    if (state.view === "compare") loadCompare();
    else if (state.view === "funds") renderFundsTable();
  }

  async function toggleWatch(code, refreshDrawer = false) {
    const res = await api("/api/watchlist", { method: "POST", body: JSON.stringify({ action: "toggle", code }) });
    state.watchlist = new Set(res.codes);
    saveLocalBackup({ watchlist: res.codes });
    state.fundList.forEach((f) => { f.in_watchlist = state.watchlist.has(f.code); });
    toast(state.watchlist.has(code) ? `已将 ${code} 加入自选` : `已移出自选 ${code}`, "ok");
    if (state.view === "funds") renderFundsTable();
    if (state.view === "overview") renderOverview();
    if (refreshDrawer) openFundDrawer(code);
  }

  function jumpToBacktest(code) {
    switchView("backtest").then(() => {
      if (![...$("bt-code").options].some((o) => o.value === code)) {
        const opt = document.createElement("option");
        opt.value = code; opt.textContent = code;
        $("bt-code").appendChild(opt);
      }
      $("bt-code").value = code;
      runDcaBacktest();
    });
  }

  function openAddHoldingPrefill(code = "", costNav = "") {
    $("hm-code").value = code;
    $("hm-shares").value = "";
    $("hm-amount").value = "";
    $("hm-cost").value = costNav;
    if ($("hm-pnl")) $("hm-pnl").value = "";
    $("hm-class").value = "A";
    $("hm-days").value = 90;
    $("fund-drawer-bg").classList.remove("open");
    $("holding-modal-bg").classList.add("open");
  }

  function editHolding(code) {
    const h = (state.portfolio?.raw_holdings || []).find((x) => x.code === code);
    if (!h) return;
    $("hm-code").value = h.code;
    $("hm-shares").value = h.shares;
    $("hm-amount").value = "";
    $("hm-cost").value = h.cost_nav;
    if ($("hm-pnl")) $("hm-pnl").value = "";
    $("hm-class").value = h.share_class || "A";
    $("hm-days").value = h.hold_days ?? 90;
    $("holding-modal-bg").classList.add("open");
  }

  async function deleteHolding(code) {
    state.portfolio = await api("/api/portfolio/holdings", {
      method: "POST",
      body: JSON.stringify({ action: "delete", code }),
    });
    if (Array.isArray(state.portfolio.raw_holdings)) saveLocalBackup({ holdings: state.portfolio.raw_holdings });
    renderPortfolio();
    toast(`已删除持仓 ${code}`, "ok");
  }

  function closeModals() {
    $("fund-drawer-bg").classList.remove("open");
    $("stock-modal-bg").classList.remove("open");
    $("holding-modal-bg").classList.remove("open");
    $("csv-modal-bg").classList.remove("open");
    $("ss-modal-bg").classList.remove("open");
    $("settings-modal-bg").classList.remove("open");
  }

  // ---------------- EVENTS ----------------
  function bindEvents() {
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.onclick = () => switchView(btn.dataset.view);
    });
    document.querySelectorAll(".m-tab").forEach((btn) => {
      btn.onclick = () => switchView(btn.dataset.view);
    });

    // Standalone News Page events
    if ($("btn-news-page-refresh")) {
      $("btn-news-page-refresh").onclick = async () => {
        const b = $("btn-news-page-refresh");
        b.disabled = true; b.textContent = "⏳ 拉取中...";
        try { await loadNewsPage(true); }
        catch (e) { toast(e.message, "err"); }
        finally { b.disabled = false; b.textContent = "🔄 刷新实时快讯"; }
      };
      $("btn-news-to-advisor").onclick = () => switchView("advisor");
      $("news-search").oninput = renderNewsPage;
      $("news-sent-filter").onchange = renderNewsPage;
      $("btn-news-reset-filter").onclick = () => {
        state.newsSector = "全部";
        $("news-search").value = "";
        $("news-sent-filter").value = "全部";
        renderNewsPage();
      };
      $("btn-np-add-custom").onclick = async () => {
        const title = $("np-custom-title").value.trim();
        if (!title) { toast("请输入消息内容", "err"); return; }
        try {
          await api("/api/news/custom", {
            method: "POST",
            body: JSON.stringify({
              action: "add",
              title,
              sector: $("np-custom-sector").value,
              sentiment: $("np-custom-sent").value,
            }),
          });
          $("np-custom-title").value = "";
          toast("已发布消息并同步至每日建议", "ok");
          await loadNewsPage(false);
        } catch (e) { toast(e.message, "err"); }
      };
    }

    $("btn-theme-toggle").onclick = () => {
      document.body.classList.toggle("light");
      localStorage.setItem("theme", document.body.classList.contains("light") ? "light" : "dark");
      switchView(state.view);
    };

    $("btn-refresh-live").onclick = async () => {
      const btn = $("btn-refresh-live");
      btn.disabled = true;
      btn.textContent = "⏳ 拉取中...";
      try {
        const res = await api("/api/refresh", { method: "POST", body: "{}" });
        toast(res.message, res.ok ? "ok" : "info");
        await loadOverview();
        if (state.view === "funds") await runFundScreen();
        if (state.view === "portfolio") await loadPortfolio();
      } catch (e) {
        toast("刷新失败：" + e.message, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "🔄 刷新实时行情";
      }
    };

    // Fund Screener
    $("btn-toggle-fund-weights").onclick = () => {
      const p = $("fund-weight-panel");
      p.style.display = p.style.display === "none" ? "grid" : "none";
    };
    ["return", "efficiency", "risk", "momentum", "cost"].forEach((k) => {
      $("fw-" + k).oninput = (e) => { $("fw-" + k + "-v").textContent = e.target.value; };
    });
    $("btn-run-fund-screen").onclick = runFundScreen;
    $("btn-reset-fund-filter").onclick = () => {
      $("f-keyword").value = ""; $("f-type").value = "全部"; $("f-sector").value = "全部";
      $("f-min-sharpe").value = ""; $("f-max-mdd").value = ""; $("f-max-fee").value = "";
      runFundScreen();
    };
    $("btn-add-fund").onclick = async () => {
      const code = $("add-fund-code").value.trim();
      try {
        const res = await api("/api/funds/add", { method: "POST", body: JSON.stringify({ code }) });
        toast(res.message + (res.source === "live" ? "（实时行情）" : "（离线演示）"), "ok");
        $("add-fund-code").value = "";
        await runFundScreen();
      } catch (e) { toast(e.message, "err"); }
    };

    // Stock Screener
    $("btn-run-stock-screen").onclick = runStockScreen;
    $("btn-reset-stock-filter").onclick = () => {
      $("s-keyword").value = ""; $("s-industry").value = "全部"; $("s-board").value = "全部";
      $("s-max-pe").value = ""; $("s-min-roe").value = ""; $("s-min-div").value = "";
      runStockScreen();
    };

    // Backtest & Fees
    $("btn-run-bt").onclick = runDcaBacktest;
    $("btn-run-fee").onclick = runFeeCompare;

    // Portfolio & Screenshot & Advisor
    $("btn-open-screenshot").onclick = openScreenshotModal;
    $("btn-adv-upload-ss").onclick = openScreenshotModal;
    $("btn-open-add-holding").onclick = () => openAddHoldingPrefill();
    $("btn-open-import-csv").onclick = () => $("csv-modal-bg").classList.add("open");
    $("btn-open-settings").onclick = openSettingsModal;

    const dz = $("ss-dropzone");
    const fi = $("ss-file-input");
    dz.onclick = () => fi.click();
    fi.onchange = (e) => handleScreenshotFiles(e.target.files);
    dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
    dz.ondragleave = () => dz.classList.remove("drag");
    dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); handleScreenshotFiles(e.dataTransfer.files); };

    $("btn-ss-parse").onclick = async () => {
      if (!state.ssImages.length) return;
      const btn = $("btn-ss-parse");
      btn.disabled = true;
      const merged = [];
      const seen = new Set();
      let engineLabel = "中文 OCR";
      try {
        for (let i = 0; i < state.ssImages.length; i++) {
          $("ss-status").textContent = `⏳ 正在识别第 ${i + 1} / ${state.ssImages.length} 张截图，云端免费版可能需 10~30 秒...`;
          const res = await api("/api/portfolio/import-screenshot", {
            method: "POST",
            body: JSON.stringify({ images: [state.ssImages[i]] }),
          });
          engineLabel = res.engine === "windows_local_ocr" ? "本机 Windows OCR" : res.engine === "tesseract_local_ocr" ? "云端 Tesseract OCR" : res.engine;
          for (const it of res.items || []) {
            const key = it.code || it.raw_name;
            if (seen.has(key)) continue;
            seen.add(key);
            merged.push(it);
          }
        }
        state.ssParsed = merged;
        $("ss-status").textContent = `✅ 共识别 ${state.ssImages.length} 张截图、匹配 ${merged.length} 只基金（引擎：${engineLabel}），请核对后导入。`;
        renderSsPreviewTable();
      } catch (e) {
        $("ss-status").textContent = "识别出错：" + e.message;
        toast("识别失败：" + e.message, "err");
      } finally {
        btn.disabled = false;
      }
    };
    $("btn-ss-apply-merge").onclick = () => applyParsedHoldings("merge");
    $("btn-ss-apply-replace").onclick = () => applyParsedHoldings("replace");

    $("btn-refresh-news").onclick = async () => {
      const btn = $("btn-refresh-news");
      btn.disabled = true; btn.textContent = "⏳ 拉取快讯中...";
      try {
        const nres = await api("/api/news/refresh", { method: "POST", body: "{}" });
        toast(nres.message || "消息已更新", nres.source === "live" ? "ok" : "info");
        await loadAdvisor();
      } catch (e) { toast(e.message, "err"); }
      finally { btn.disabled = false; btn.textContent = "📰 刷新今日消息"; }
    };
    $("btn-add-custom-news").onclick = async () => {
      const title = $("custom-news-title").value.trim();
      if (!title) { toast("请输入消息内容", "err"); return; }
      try {
        await api("/api/news/custom", {
          method: "POST",
          body: JSON.stringify({
            action: "add",
            title,
            sector: $("custom-news-sector").value,
            sentiment: $("custom-news-sent").value,
          }),
        });
        $("custom-news-title").value = "";
        toast("已加入今日消息并重算调仓建议", "ok");
        await loadAdvisor();
      } catch (e) { toast(e.message, "err"); }
    };
    $("btn-clear-custom-news").onclick = async () => {
      await api("/api/news/custom", { method: "POST", body: JSON.stringify({ action: "clear" }) });
      await loadAdvisor();
      toast("已清空手动消息", "ok");
    };
    $("btn-save-settings").onclick = async () => {
      try {
        const prefs = {
          daily_budget: Number($("set-budget").value || 100),
          take_profit_pct: Number($("set-tp").value || 15) / 100,
          risk_profile: $("set-risk").value,
        };
        await api("/api/settings", {
          method: "POST",
          body: JSON.stringify({
            ...prefs,
            vision_provider: $("set-provider").value,
            vision_api_key: $("set-apikey").value.trim(),
            vision_base_url: $("set-baseurl").value.trim(),
            vision_model: $("set-model").value.trim(),
          }),
        });
        saveLocalBackup({ prefs });
        closeModals();
        toast("设置已保存并重新生成建议", "ok");
        if (state.view === "advisor") await loadAdvisor();
      } catch (e) { toast(e.message, "err"); }
    };

    $("btn-reset-demo-holdings").onclick = async () => {
      state.portfolio = await api("/api/portfolio/holdings", { method: "POST", body: JSON.stringify({ action: "reset_demo" }) });
      try { const cur = readLocalBackup() || {}; delete cur.holdings; localStorage.setItem(BACKUP_KEY, JSON.stringify(cur)); } catch (_) {}
      renderPortfolio();
      toast("已恢复示例支付宝持仓", "ok");
    };
    $("btn-save-holding").onclick = async () => {
      try {
        const pnlVal = $("hm-pnl")?.value;
        const item = {
          code: $("hm-code").value.trim(),
          shares: Number($("hm-shares").value || 0),
          amount: Number($("hm-amount").value || 0),
          cost_nav: $("hm-cost").value ? Number($("hm-cost").value) : undefined,
          holding_pnl: pnlVal !== "" && pnlVal !== undefined ? Number(pnlVal) : undefined,
          share_class: $("hm-class").value,
          hold_days: Number($("hm-days").value || 0),
        };
        state.portfolio = await api("/api/portfolio/holdings", {
          method: "POST",
          body: JSON.stringify({ action: "upsert", item }),
        });
        if (Array.isArray(state.portfolio.raw_holdings)) saveLocalBackup({ holdings: state.portfolio.raw_holdings });
        closeModals();
        renderPortfolio();
        toast(`已保存持仓 ${item.code}`, "ok");
      } catch (e) { toast(e.message, "err"); }
    };
    $("btn-confirm-csv").onclick = async () => {
      try {
        state.portfolio = await api("/api/portfolio/holdings", {
          method: "POST",
          body: JSON.stringify({ action: "import_csv", csv: $("csv-input").value }),
        });
        if (Array.isArray(state.portfolio.raw_holdings)) saveLocalBackup({ holdings: state.portfolio.raw_holdings });
        closeModals();
        renderPortfolio();
        toast("CSV 持仓导入成功", "ok");
      } catch (e) { toast(e.message, "err"); }
    };

    // Compare
    $("cmp-days").onchange = loadCompare;
    $("btn-clear-compare").onclick = () => { state.compareCodes = []; loadCompare(); };

    // Close modals on backdrop click
    ["fund-drawer-bg", "stock-modal-bg", "holding-modal-bg", "csv-modal-bg", "ss-modal-bg", "settings-modal-bg"].forEach((id) => {
      $(id).onclick = (e) => { if (e.target.id === id) closeModals(); };
    });

    // Redraw on resize
    let rt = null;
    window.addEventListener("resize", () => {
      clearTimeout(rt);
      rt = setTimeout(() => {
        if (state.view === "overview") renderOverview();
        else if (state.view === "backtest") { drawBacktestChart(); drawFeeChart(); }
        else if (state.view === "portfolio") renderPortfolio();
        else if (state.view === "compare" && state.lastCompare) loadCompare();
      }, 160);
    });
  }

  async function init() {
    if (localStorage.getItem("theme") === "light") document.body.classList.add("light");
    bindEvents();
    updateCompareBadge();
    try {
      const auth = await api("/api/auth/status");
      if (auth.auth_enabled && $("btn-logout")) {
        $("btn-logout").style.display = "inline-flex";
        $("btn-logout").onclick = async () => {
          await api("/api/auth/logout", { method: "POST", body: "{}" });
          location.href = "/login";
        };
      }
    } catch (_) {}
    await syncBackupOnInit();
    await loadPresets();
    await loadOverview();
    await runFundScreen(); // pre-populate backtest fund dropdown & cache
  }

  init().catch((e) => toast("初始化失败：" + e.message, "err"));

  return {
    switchView,
    openFundDrawer,
    openStockFunds,
    toggleCompare,
    toggleWatch,
    jumpToBacktest,
    openAddHoldingPrefill,
    editHolding,
    deleteHolding,
    deleteCustomNews,
    updateSsRow,
    removeSsRow,
    closeModals,
    get state() { return state; },
  };
})();
