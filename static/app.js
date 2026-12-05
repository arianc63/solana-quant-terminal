const $ = (id) => document.getElementById(id);

let currentReport = null;

function fmtUsd(n) {
  if (!n || Number.isNaN(n)) return "$0";
  if (n < 0.0001) return "$" + n.toExponential(2);
  if (n < 1) return "$" + n.toFixed(4);
  if (n >= 1_000_000) return "$" + (n / 1_000_000).toFixed(2) + "M";
  if (n >= 1_000) return "$" + n.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return "$" + n.toFixed(2);
}

function isSolanaAddr(s) {
  return /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(s.trim());
}

async function fetchJson(url) {
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function calcEmaSeries(closes, period) {
  const out = new Array(closes.length).fill(null);
  if (closes.length < period) return out;
  let sma = 0;
  for (let i = 0; i < period; i++) sma += closes[i];
  sma /= period;
  out[period - 1] = sma;
  const k = 2 / (period + 1);
  let prev = sma;
  for (let i = period; i < closes.length; i++) {
    prev = closes[i] * k + prev * (1 - k);
    out[i] = prev;
  }
  return out;
}

function drawCandles(candles) {
  const canvas = $("candleCanvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  if (!candles || candles.length < 2) {
    ctx.fillStyle = "#8b9bb4";
    ctx.font = "14px sans-serif";
    ctx.fillText("Not enough OHLCV candle data for this pool.", 24, 40);
    return;
  }

  const padL = 14, padR = 72, padT = 18, padB = 46;
  const chartW = W - padL - padR;
  const chartH = H - padT - padB;

  const highs = candles.map((c) => c.high);
  const lows = candles.map((c) => c.low);
  const maxP = Math.max(...highs);
  const minP = Math.min(...lows);
  const span = maxP - minP || 1;
  const maxVol = Math.max(...candles.map((c) => c.volume || 0), 1);

  const yOf = (p) => padT + ((maxP - p) / span) * chartH;
  const step = chartW / candles.length;
  const barW = Math.max(3, Math.min(12, step * 0.65));

  // Grid lines + right axis labels
  ctx.strokeStyle = "#1b263d";
  ctx.fillStyle = "#8b9bb4";
  ctx.font = "11px monospace";
  for (let i = 0; i <= 4; i++) {
    const y = padT + (chartH / 4) * i;
    const val = maxP - (span / 4) * i;
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(W - padR, y);
    ctx.stroke();
    ctx.fillText(fmtUsd(val), W - padR + 6, y + 4);
  }

  // Volume bars + Candlesticks
  candles.forEach((c, i) => {
    const x = padL + i * step + step / 2;
    const isUp = c.close >= c.open;
    const color = isUp ? "#10b981" : "#ef4444";

    const volH = (c.volume / maxVol) * 38;
    ctx.fillStyle = isUp ? "rgba(16,185,129,0.22)" : "rgba(239,68,68,0.22)";
    ctx.fillRect(x - barW / 2, H - 10 - volH, barW, volH);

    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(x, yOf(c.high));
    ctx.lineTo(x, yOf(c.low));
    ctx.stroke();

    const top = yOf(Math.max(c.open, c.close));
    const bot = yOf(Math.min(c.open, c.close));
    ctx.fillStyle = color;
    ctx.fillRect(x - barW / 2, top, barW, Math.max(2, bot - top));
  });

  // EMA 9 & EMA 21 overlays
  const closes = candles.map((c) => c.close);
  const drawLine = (series, stroke) => {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    let started = false;
    series.forEach((v, i) => {
      if (v === null) return;
      const x = padL + i * step + step / 2;
      const y = yOf(v);
      if (!started) { ctx.moveTo(x, y); started = true; }
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  };
  drawLine(calcEmaSeries(closes, 9), "#3b82f6");
  drawLine(calcEmaSeries(closes, 21), "#f59e0b");

  // Bollinger Bands (20, 2 sigma)
  if ($("toggleBollinger") && $("toggleBollinger").checked && closes.length >= 20) {
    const upper = new Array(closes.length).fill(null);
    const lower = new Array(closes.length).fill(null);
    for (let i = 19; i < closes.length; i++) {
      const slice = closes.slice(i - 19, i + 1);
      const mean = slice.reduce((a, b) => a + b, 0) / 20;
      const sd = Math.sqrt(slice.reduce((a, b) => a + (b - mean) ** 2, 0) / 20);
      upper[i] = mean + 2 * sd;
      lower[i] = mean - 2 * sd;
    }
    ctx.setLineDash([4, 4]);
    drawLine(upper, "rgba(148, 163, 184, 0.55)");
    drawLine(lower, "rgba(148, 163, 184, 0.55)");
    ctx.setLineDash([]);
  }

  canvas.onmousemove = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const scaleX = W / rect.width;
    const mx = (ev.clientX - rect.left) * scaleX;
    const idx = Math.max(0, Math.min(candles.length - 1, Math.floor((mx - padL) / step)));
    const c = candles[idx];
    const dt = new Date(c.ts * 1000).toISOString().slice(0, 16).replace("T", " ");
    $("candleHoverInfo").textContent = `${dt} UTC | O:${fmtUsd(c.open)} H:${fmtUsd(c.high)} L:${fmtUsd(c.low)} C:${fmtUsd(c.close)} Vol:${fmtUsd(c.volume)}`;
  };
}

async function runAnalysis(address) {
  const tf = $("timeframeSelect").value;
  const tradeUsd = parseFloat($("tradeSizeInput").value) || 1000;

  $("quantSection").classList.remove("hidden");
  $("loadingBanner").classList.remove("hidden");
  $("errorBanner").classList.add("hidden");
  $("quantContent").classList.add("hidden");
  $("searchResults").classList.add("hidden");

  try {
    const data = await fetchJson(
      `/api/analyze?address=${encodeURIComponent(address)}&tf=${encodeURIComponent(tf)}&trade_usd=${encodeURIComponent(tradeUsd)}`
    );
    currentReport = data;
    renderAnalysis(data);
  } catch (err) {
    $("errorBanner").textContent = `Quant scan failed: ${err.message}`;
    $("errorBanner").classList.remove("hidden");
  } finally {
    $("loadingBanner").classList.add("hidden");
  }
}

function renderAnalysis(d) {
  const m = d.market;
  const r = d.risk;
  const arb = d.arbitrage;
  const flow = d.order_flow;

  $("assetName").textContent = d.name;
  $("assetSymbol").textContent = d.symbol;
  $("assetAddress").textContent = d.address;
  const img = $("assetImg");
  if (d.image_url) { img.src = d.image_url; img.classList.remove("hidden"); }
  else img.classList.add("hidden");

  $("jupLink").href = `https://jup.ag/swap/SOL-${encodeURIComponent(d.address)}`;

  $("kpiPrice").textContent = fmtUsd(m.price_usd);
  $("kpiRsi").textContent = r.rsi_14 !== null ? `${r.rsi_14}` : "N/A";
  $("kpiVol").textContent = `${r.annualized_volatility_pct}%`;
  $("kpiDd").textContent = `-${r.max_drawdown_pct}%`;
  $("kpiVar").textContent = `-${r.var_95_pct}%`;
  $("kpiTurnover").textContent = `${m.turnover_ratio}x`;

  const retBadge = $("periodReturnBadge");
  retBadge.textContent = `${r.period_return_pct >= 0 ? "+" : ""}${r.period_return_pct}% (${d.timeframe})`;
  retBadge.style.color = r.period_return_pct >= 0 ? "#10b981" : "#ef4444";

  drawCandles(d.candles);

  // Backtest & Key Levels strip
  const bt = r.backtest || {};
  $("backtestStrip").innerHTML = `
    <div class="kpi"><span>EMA(9/21) Return</span><strong class="${(bt.strategy_return_pct || 0) >= 0 ? "green" : "red"}">${bt.strategy_return_pct ?? 0}%</strong></div>
    <div class="kpi"><span>Buy &amp; Hold</span><strong class="${(bt.buy_hold_return_pct || 0) >= 0 ? "green" : "red"}">${bt.buy_hold_return_pct ?? 0}%</strong></div>
    <div class="kpi"><span>Signals / Win Rate</span><strong>${bt.trades ?? 0} / ${bt.win_rate_pct ?? 0}%</strong></div>
    <div class="kpi"><span>20-Bar Support</span><strong class="green">${fmtUsd(r.support_usd)}</strong></div>
    <div class="kpi"><span>20-Bar Resistance</span><strong class="red">${fmtUsd(r.resistance_usd)}</strong></div>
  `;

  // Arbitrage box
  if (arb.buy_pool && arb.sell_pool) {
    const edgeColor = arb.has_opportunity ? "green" : "muted";
    $("arbBox").innerHTML = `
      <p>Gross Pool Spread: <strong>${arb.gross_spread_pct}%</strong></p>
      <p>Net Edge (after $${d.trade_usd.toLocaleString()} slippage + 0.50% DEX fees): <strong class="${edgeColor}">${arb.net_edge_pct}%</strong></p>
      <p class="small muted">Buy Pool: ${arb.buy_pool}<br/>Sell Pool: ${arb.sell_pool}</p>
    `;
  } else {
    $("arbBox").innerHTML = `<p class="muted small">Need at least 2 liquid pools (&ge;$5,000 reserve) to compute arbitrage spread.</p>`;
  }

  // Order flow box
  $("flowBox").innerHTML = `
    <p>24h Buys: <strong class="green">${flow.buys_24h.toLocaleString()}</strong> | Sells: <strong class="red">${flow.sells_24h.toLocaleString()}</strong></p>
    <div class="flow-bar-wrap"><div class="flow-bar-buy" style="width:${flow.buy_pressure_pct}%"></div></div>
    <p class="small muted">Buy Pressure: <strong>${flow.buy_pressure_pct}%</strong> of total DEX transactions</p>
  `;

  // Pools table
  const tbody = $("poolsTbody");
  tbody.innerHTML = "";
  for (const p of d.pools) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${p.name}</td>
      <td>${p.dex}</td>
      <td class="mono">${fmtUsd(p.price_usd)}</td>
      <td class="mono">${fmtUsd(p.reserve_usd)}</td>
      <td class="mono">${fmtUsd(p.volume_24h_usd)}</td>
      <td class="mono">${p.turnover_24h}x</td>
      <td class="mono ${p.est_slippage_pct > 2 ? "red" : "green"}">${p.est_slippage_pct}%</td>
    `;
    tbody.appendChild(tr);
  }

  $("quantContent").classList.remove("hidden");
}

function exportCsv() {
  if (!currentReport) return;
  const rows = ["timestamp,open,high,low,close,volume"];
  for (const c of currentReport.candles || []) {
    rows.push(`${c.ts},${c.open},${c.high},${c.low},${c.close},${c.volume}`);
  }
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${currentReport.symbol || "solana"}_${currentReport.timeframe}_ohlcv.csv`;
  a.click();
}

async function handleSearch(e) {
  e.preventDefault();
  const q = $("tokenInput").value.trim();
  if (!q) return;
  if (isSolanaAddr(q)) {
    await runAnalysis(q);
    return;
  }
  const box = $("searchResults");
  box.innerHTML = `<div class="search-item muted">Searching CoinGecko...</div>`;
  box.classList.remove("hidden");
  try {
    const data = await fetchJson(`/api/search?q=${encodeURIComponent(q)}`);
    box.innerHTML = "";
    if (!data.results.length) {
      box.innerHTML = `<div class="search-item muted">No match found. Paste a Solana mint address directly.</div>`;
      return;
    }
    for (const c of data.results) {
      const item = document.createElement("div");
      item.className = "search-item";
      item.innerHTML = `<span><strong>${c.name}</strong> (${c.symbol})</span><span class="muted">${c.rank ? "#" + c.rank : "Select"}</span>`;
      item.onclick = async () => {
        const res = await fetchJson(`/api/resolve?id=${encodeURIComponent(c.id)}`);
        if (!res.solana_address) {
          box.innerHTML = `<div class="search-item muted">No Solana mint address found for ${c.name}.</div>`;
          return;
        }
        $("tokenInput").value = res.solana_address;
        await runAnalysis(res.solana_address);
      };
      box.appendChild(item);
    }
  } catch (err) {
    box.innerHTML = `<div class="search-item muted">Error: ${err.message}</div>`;
  }
}

async function loadBenchmarks() {
  try {
    const data = await fetchJson("/api/benchmarks");
    const box = $("benchmarkChips");
    box.innerHTML = "";
    for (const t of data.tokens) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip";
      btn.textContent = t.symbol;
      btn.onclick = () => {
        $("tokenInput").value = t.address;
        runAnalysis(t.address);
      };
      box.appendChild(btn);
    }
  } catch {}
}

async function loadTrending() {
  const grid = $("trendingGrid");
  grid.innerHTML = `<p class="muted small">Loading live Solana pools...</p>`;
  try {
    const data = await fetchJson("/api/trending");
    grid.innerHTML = "";
    for (const p of data.pools) {
      const card = document.createElement("div");
      card.className = "trending-card";
      const chg = p.price_change_24h || 0;
      card.innerHTML = `
        <strong>${p.pool_name}</strong>
        <div class="small ${chg >= 0 ? "green" : "red"}">${chg >= 0 ? "+" : ""}${chg.toFixed(1)}% (24h)</div>
        <div class="muted small">Liq: ${fmtUsd(p.reserve_usd)} • Turnover: ${p.turnover}x</div>
      `;
      card.onclick = () => {
        $("tokenInput").value = p.token_address;
        runAnalysis(p.token_address);
        window.scrollTo({ top: 0, behavior: "smooth" });
      };
      grid.appendChild(card);
    }
  } catch (err) {
    grid.innerHTML = `<p class="muted small">Could not load trending pools: ${err.message}</p>`;
  }
}

async function loadPortfolio(pubkey) {
  $("portfolioPanel").classList.remove("hidden");
  $("portfolioPubkey").textContent = pubkey;
  $("portfolioTableWrap").innerHTML = `<p class="muted small">Valuating Solana holdings with CoinGecko multi-token API...</p>`;
  try {
    const d = await fetchJson(`/api/portfolio?pubkey=${encodeURIComponent(pubkey)}`);
    $("portfolioTotalBadge").textContent = fmtUsd(d.total_usd);
    $("portfolioHhiBadge").textContent = `HHI: ${d.hhi} (${d.concentration_label})`;

    const rows = d.holdings
      .filter((h) => h.usd_value > 0 || h.mint === "So11111111111111111111111111111111111111112")
      .map((h) => `
        <tr>
          <td><button class="chip" onclick="window._pickMint('${h.mint}')">${h.symbol}</button></td>
          <td class="mono">${h.amount}</td>
          <td class="mono">${fmtUsd(h.price_usd)}</td>
          <td class="mono">${fmtUsd(h.usd_value)}</td>
          <td class="mono">${h.weight_pct ?? 0}%</td>
        </tr>
      `)
      .join("");
    $("portfolioTableWrap").innerHTML = `
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>Asset (click to scan)</th><th>Balance</th><th>Price</th><th>Value</th><th>Weight</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  } catch (err) {
    $("portfolioTableWrap").innerHTML = `<p class="muted small">Portfolio scan failed: ${err.message}</p>`;
  }
}

window._pickMint = (mint) => {
  $("tokenInput").value = mint;
  runAnalysis(mint);
};

async function connectWallet() {
  const provider = window.solana || window.solflare;
  if (!provider) {
    alert("No Solana wallet extension found. Click 'Demo Portfolio Risk' to inspect a live mainnet portfolio.");
    return;
  }
  const resp = await provider.connect();
  const pk = (resp && resp.publicKey ? resp.publicKey : provider.publicKey).toString();
  await loadPortfolio(pk);
}

document.addEventListener("DOMContentLoaded", () => {
  $("searchForm").addEventListener("submit", handleSearch);
  $("timeframeSelect").addEventListener("change", () => {
    if (currentReport) runAnalysis(currentReport.address);
  });
  $("connectWalletBtn").addEventListener("click", connectWallet);
  $("demoPortfolioBtn").addEventListener("click", () => loadPortfolio("vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36NKPTg"));
  $("refreshTrendingBtn").addEventListener("click", loadTrending);
  $("exportCsvBtn").addEventListener("click", exportCsv);
  $("toggleBollinger").addEventListener("change", () => {
    if (currentReport) drawCandles(currentReport.candles);
  });
  loadBenchmarks();
  loadTrending();
});
