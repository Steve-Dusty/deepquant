import './styles/deepquant-dash.css';

/**
 * Deep Quant — Full-Screen Trading Agents Dashboard
 * ==================================================
 * Standalone page at /deepquant.html
 * 
 * Shows:
 *  - Live market data from WorldMonitor APIs (always available)
 *  - Agent activity from the Python engine (when running)
 *  - 3D force graph of agent communication
 *  - Pipeline progress, event feed, portfolio, P&L
 */

// ── Types ───────────────────────────────────────────────────────────────

interface AgentNode {
  id: string; group: string; layer: number; active: boolean; done: boolean;
  x: number; y: number; z: number; vx: number; vy: number; vz: number;
}

interface AgentEdge { source: string; target: string; active: boolean; }

interface EngineState {
  timestamp: number; cycle: number; currentLayer: number; layerName: string;
  capital: number; initialCapital: number; totalPnl: number; goal: string;
  tickers: string[]; positions: any[]; trades: any[]; events: any[];
  graph: { nodes: AgentNode[]; edges: AgentEdge[] }; activeAgents: string[];
}

interface MarketQuote { symbol: string; name: string; price: number; change: number; sparkline?: number[]; }
interface PredictionMarket { title: string; yesPrice?: number; yes_price?: number; volume?: number; source?: string; category?: string; url?: string; }

// ── Constants ───────────────────────────────────────────────────────────

const LAYERS = ['Goal', 'Scan', 'Technical', 'Sentiment', 'Fundamental', 'Macro', 'Cross-Corr', 'Risk', "Devil's Adv", 'Strategy', 'Execution', 'Trade'];
const GROUP_COLORS: Record<string, string> = { plan: '#06b6d4', scan: '#f59e0b', analysis: '#22c55e', synthesis: '#8b5cf6', risk: '#ef4444', execution: '#3b82f6' };
const EVENT_COLORS: Record<string, string> = { agent_start: '#f59e0b', agent_done: '#22c55e', finding: '#06b6d4', trade_executed: '#22c55e', agent_error: '#ef4444', cycle_start: '#8b5cf6', cycle_complete: '#3b82f6', warning: '#f97316' };

const DEFAULT_NODES: AgentNode[] = [
  { id: 'GoalDecomposer', group: 'plan', layer: 1, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'MarketScanner', group: 'scan', layer: 2, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'TechnicalAnalyst', group: 'analysis', layer: 3, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'SentimentAnalyst', group: 'analysis', layer: 4, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'FundamentalAnalyst', group: 'analysis', layer: 5, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'MacroAnalyst', group: 'analysis', layer: 6, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'CrossCorrelation', group: 'synthesis', layer: 7, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'RiskManager', group: 'risk', layer: 8, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'DevilsAdvocate', group: 'risk', layer: 9, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'StrategySynthesizer', group: 'synthesis', layer: 10, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'ExecutionPlanner', group: 'execution', layer: 11, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
  { id: 'TradeExecutor', group: 'execution', layer: 12, active: false, done: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 },
];

const DEFAULT_EDGES: AgentEdge[] = [
  { source: 'GoalDecomposer', target: 'MarketScanner', active: false },
  { source: 'MarketScanner', target: 'TechnicalAnalyst', active: false },
  { source: 'MarketScanner', target: 'SentimentAnalyst', active: false },
  { source: 'MarketScanner', target: 'FundamentalAnalyst', active: false },
  { source: 'TechnicalAnalyst', target: 'CrossCorrelation', active: false },
  { source: 'SentimentAnalyst', target: 'CrossCorrelation', active: false },
  { source: 'FundamentalAnalyst', target: 'CrossCorrelation', active: false },
  { source: 'MacroAnalyst', target: 'CrossCorrelation', active: false },
  { source: 'CrossCorrelation', target: 'RiskManager', active: false },
  { source: 'RiskManager', target: 'DevilsAdvocate', active: false },
  { source: 'DevilsAdvocate', target: 'StrategySynthesizer', active: false },
  { source: 'StrategySynthesizer', target: 'ExecutionPlanner', active: false },
  { source: 'ExecutionPlanner', target: 'TradeExecutor', active: false },
  { source: 'MacroAnalyst', target: 'RiskManager', active: false },
];

// ── State ───────────────────────────────────────────────────────────────

let engine: EngineState | null = null;
let nodes: AgentNode[] = [];
let edges: AgentEdge[] = [...DEFAULT_EDGES];
let markets: PredictionMarket[] = [];
let quotes: MarketQuote[] = [];
let macroVerdict = '';
let macroSignals: Record<string, any> = {};
let fearGreed: any = {};
let pnlHistory: number[] = [];
let rotationAngle = 0;
let canvas: HTMLCanvasElement | null = null;
void 0; // animFrame holder

let engineConnected = false;

// ── Init ────────────────────────────────────────────────────────────────

function init() {
  const app = document.getElementById('dq-app')!;
  app.innerHTML = `
    <div class="dq-dash">
      <header class="dq-dash-header">
        <div class="dq-dash-brand">
          <span class="dq-logo">DQ</span>
          <span class="dq-dash-title">DEEP QUANT</span>
          <span class="dq-badge">TRADING AGENTS</span>
          <a href="/" class="dq-back-link">&larr; World Monitor</a>
        </div>
        <div class="dq-dash-stats" id="dq-stats"></div>
      </header>
      <div class="dq-dash-body">
        <div class="dq-dash-col dq-col-graph">
          <div class="dq-section-head">AGENT NETWORK</div>
          <canvas id="dq-canvas"></canvas>
          <div class="dq-graph-legend" id="dq-legend"></div>
        </div>
        <div class="dq-dash-col dq-col-feed">
          <div class="dq-section-head">LIVE FEED</div>
          <div class="dq-feed-scroll" id="dq-feed"></div>
        </div>
        <div class="dq-dash-col dq-col-market">
          <div class="dq-section-head">LIVE MARKETS</div>
          <div class="dq-market-scroll" id="dq-markets"></div>
        </div>
      </div>
      <div class="dq-dash-bottom">
        <div class="dq-bottom-left">
          <div class="dq-section-head">PIPELINE</div>
          <div id="dq-pipeline" class="dq-pipeline-row"></div>
        </div>
        <div class="dq-bottom-right">
          <div class="dq-section-head">PORTFOLIO</div>
          <div id="dq-portfolio"></div>
        </div>
      </div>
    </div>
  `;

  // Init force graph nodes — spread them in a wide ring
  nodes = DEFAULT_NODES.map((n, i) => {
    const angle = (i / DEFAULT_NODES.length) * Math.PI * 2;
    const r = 300 + (i % 3) * 80;
    return { ...n, x: Math.cos(angle) * r, y: Math.sin(angle) * r, z: (n.layer - 6) * 60, vx: 0, vy: 0, vz: 0 };
  });

  canvas = document.getElementById('dq-canvas') as HTMLCanvasElement;
  resizeCanvas();
  window.addEventListener('resize', resizeCanvas);
  setupMouseInteraction();

  // Render legend
  const legend = document.getElementById('dq-legend')!;
  legend.innerHTML = Object.entries(GROUP_COLORS).map(([g, c]) =>
    `<span class="dq-legend-item"><span class="dq-legend-dot" style="background:${c}"></span>${g}</span>`
  ).join('');

  // Start everything
  animate();
  poll();
  setInterval(poll, 2000);
}

// ── Mouse Interaction ───────────────────────────────────────────────────
let dragNode: AgentNode | null = null;
let mouseX = 0, mouseY = 0;
let hoveredNode: AgentNode | null = null;

function setupMouseInteraction() {
  if (!canvas) return;
  const cvs = canvas;

  cvs.style.cursor = 'grab';

  cvs.addEventListener('mousedown', (e) => {
    const rect = cvs.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const mx = (e.clientX - rect.left) * dpr;
    const my = (e.clientY - rect.top) * dpr;
    const W = cvs.width, H = cvs.height;
    const cosR = Math.cos(rotationAngle), sinR = Math.sin(rotationAngle);

    // Find closest node
    let closest: AgentNode | null = null;
    let closestDist = 30 * dpr; // click radius
    for (const n of nodes) {
      const rx = n.x * cosR - n.z * sinR;
      const rz = n.x * sinR + n.z * cosR;
      const p = 600 / (600 + rz);
      const sx = W / 2 + rx * p;
      const sy = H / 2 + n.y * p;
      const d = Math.sqrt((mx - sx) ** 2 + (my - sy) ** 2);
      if (d < closestDist) { closest = n; closestDist = d; }
    }
    if (closest) {
      dragNode = closest;
      cvs.style.cursor = 'grabbing';
    }
  });

  cvs.addEventListener('mousemove', (e) => {
    const rect = cvs.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    mouseX = (e.clientX - rect.left) * dpr;
    mouseY = (e.clientY - rect.top) * dpr;

    if (dragNode) {
      const W = cvs.width, H = cvs.height;
      // Map screen position back to world (simplified — ignore rotation for drag)
      dragNode.x = (mouseX - W / 2) * 1.2;
      dragNode.y = (mouseY - H / 2) * 1.2;
      dragNode.vx = 0; dragNode.vy = 0; dragNode.vz = 0;
    } else {
      // Hover detection
      const W = cvs.width, H = cvs.height;
      const cosR = Math.cos(rotationAngle), sinR = Math.sin(rotationAngle);
      hoveredNode = null;
      for (const n of nodes) {
        const rx = n.x * cosR - n.z * sinR;
        const rz = n.x * sinR + n.z * cosR;
        const p = 600 / (600 + rz);
        const sx = W / 2 + rx * p;
        const sy = H / 2 + n.y * p;
        if (Math.sqrt((mouseX - sx) ** 2 + (mouseY - sy) ** 2) < 25 * dpr) {
          hoveredNode = n;
          break;
        }
      }
      cvs.style.cursor = hoveredNode ? 'pointer' : 'grab';
    }
  });

  cvs.addEventListener('mouseup', () => {
    dragNode = null;
    cvs.style.cursor = hoveredNode ? 'pointer' : 'grab';
  });

  cvs.addEventListener('mouseleave', () => {
    dragNode = null;
    hoveredNode = null;
  });
}

function resizeCanvas() {
  if (!canvas) return;
  const rect = canvas.parentElement!.getBoundingClientRect();
  canvas.width = rect.width * (window.devicePixelRatio || 1);
  canvas.height = rect.height * (window.devicePixelRatio || 1);
  canvas.style.width = rect.width + 'px';
  canvas.style.height = rect.height + 'px';
}

// ── Data Fetching ───────────────────────────────────────────────────────

async function poll() {
  // Fetch engine state
  try {
    const r = await fetch('/api/deepquant-state');
    if (r.ok) {
      engine = await r.json();
      engineConnected = !!(engine && engine.cycle > 0);
      if (engine?.graph?.nodes) {
        for (const raw of engine.graph.nodes) {
          const existing = nodes.find(n => n.id === raw.id);
          if (existing) {
            // Pulse: when a node becomes active, give it a velocity kick
            if (!existing.active && raw.active) {
              existing.vx += (Math.random() - 0.5) * 40;
              existing.vy += (Math.random() - 0.5) * 40;
              existing.vz += (Math.random() - 0.5) * 20;
            }
            existing.active = raw.active;
            existing.done = raw.done;
          }
        }
        edges = engine.graph.edges;
      }
      if (engine) {
        pnlHistory.push(engine.totalPnl);
        if (pnlHistory.length > 100) pnlHistory.shift();
      }
    }
  } catch { /* engine not running */ }

  // Fetch live WorldMonitor data (always, even without engine)
  try {
    const [marketsR, quotesR, macroR, fgR] = await Promise.allSettled([
      fetch('/api/prediction/v1/list-prediction-markets'),
      fetch('/api/market/v1/list-market-quotes?symbols=AAPL,NVDA,TSLA,MSFT,GOOGL,AMZN,META,BTC-USD'),
      fetch('/api/economic/v1/get-macro-signals'),
      fetch('/api/market/v1/get-fear-greed-index'),
    ]);
    if (marketsR.status === 'fulfilled' && marketsR.value.ok) {
      const d = await marketsR.value.json();
      markets = d.markets || [];
    }
    if (quotesR.status === 'fulfilled' && quotesR.value.ok) {
      const d = await quotesR.value.json();
      quotes = d.quotes || [];
    }
    if (macroR.status === 'fulfilled' && macroR.value.ok) {
      const d = await macroR.value.json();
      macroVerdict = d.verdict || '';
      macroSignals = d.signals || {};
    }
    if (fgR.status === 'fulfilled' && fgR.value.ok) {
      fearGreed = await fgR.value.json();
    }
  } catch { /* WM not available */ }

  render();
}

// ── Render ──────────────────────────────────────────────────────────────

function render() {
  renderStats();
  renderFeed();
  renderMarkets();
  renderPipeline();
  renderPortfolio();
}

function renderStats() {
  const el = document.getElementById('dq-stats');
  if (!el) return;
  const cap = engine?.capital || 0;
  const pnl = engine?.totalPnl || 0;
  const pnlPct = engine?.initialCapital ? ((pnl / engine.initialCapital) * 100).toFixed(1) : '0.0';
  const pnlSign = pnl >= 0 ? '+' : '';
  const pnlCls = pnl >= 0 ? 'dq-positive' : 'dq-negative';
  const cycle = engine?.cycle || 0;
  const layer = engine?.layerName || 'Idle';
  const fgVal = fearGreed?.compositeScore ?? fearGreed?.value ?? '—';
  const fgLabel = fearGreed?.compositeLabel ?? fearGreed?.label ?? '';
  const connected = engineConnected ? '<span class="dq-connected">ENGINE LIVE</span>' : '<span class="dq-disconnected">ENGINE OFFLINE</span>';
  
  el.innerHTML = `
    ${connected}
    <div class="dq-stat"><span class="dq-stat-label">CAPITAL</span><span class="dq-stat-val">$${cap.toLocaleString()}</span></div>
    <div class="dq-stat"><span class="dq-stat-label">P&L</span><span class="dq-stat-val ${pnlCls}">${pnlSign}$${Math.abs(pnl).toLocaleString()} (${pnlSign}${pnlPct}%)</span></div>
    <div class="dq-stat"><span class="dq-stat-label">CYCLE</span><span class="dq-stat-val">${cycle}</span></div>
    <div class="dq-stat"><span class="dq-stat-label">LAYER</span><span class="dq-stat-val">${layer}</span></div>
    <div class="dq-stat"><span class="dq-stat-label">MACRO</span><span class="dq-stat-val ${macroVerdict === 'BEARISH' ? 'dq-negative' : macroVerdict === 'BULLISH' ? 'dq-positive' : ''}">${macroVerdict || '—'}</span></div>
    <div class="dq-stat"><span class="dq-stat-label">FEAR/GREED</span><span class="dq-stat-val">${fgVal} ${fgLabel}</span></div>
  `;
}

function renderFeed() {
  const el = document.getElementById('dq-feed');
  if (!el) return;
  const events = engine?.events ? [...engine.events].reverse().slice(0, 50) : [];
  if (events.length === 0) {
    el.innerHTML = '<div class="dq-empty">Start the DeepQuant engine to see agent activity<br><code style="color:#06b6d4;font-size:10px">cd deep-quant && python3 -m deepquant</code></div>';
    return;
  }
  el.innerHTML = events.map(ev => {
    const time = ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '';
    const color = EVENT_COLORS[ev.type] || '#666';
    return `<div class="dq-ev"><span class="dq-ev-t">${time}</span><span class="dq-ev-a" style="color:${color}">${ev.agent}</span><span class="dq-ev-c">${(ev.content || '').slice(0, 100)}</span></div>`;
  }).join('');
}

function renderMarkets() {
  const el = document.getElementById('dq-markets');
  if (!el) return;

  let html = '';

  // Show what the engine is ACTUALLY trading (from engine state)
  if (engine?.positions && engine.positions.length > 0) {
    html += '<div class="dq-mkt-section">ACTIVE TRADES (ENGINE)</div>';
    html += engine.positions.map((p: any) => {
      const pct = Math.round((p.score || 50));
      return `<div class="dq-mkt-row">
        <div class="dq-mkt-title">${p.ticker || p.thesis || '?'}</div>
        <div class="dq-mkt-bar"><div class="dq-mkt-yes" style="width:${pct}%"><span>${p.side?.toUpperCase() || 'YES'} @ ${(p.entryPrice * 100).toFixed(0)}%</span></div></div>
        <div class="dq-mkt-meta">Cost: $${p.quantity || 0} contracts | Score: ${p.score || '?'}%</div>
      </div>`;
    }).join('');
  }

  // Engine events as market context
  if (engine?.events && engine.events.length > 0) {
    const tradeEvents = engine.events.filter((e: any) => e.type === 'trade_executed' || e.content?.includes('BUY'));
    if (tradeEvents.length > 0) {
      html += '<div class="dq-mkt-section">RECENT TRADES</div>';
      html += tradeEvents.slice(-5).reverse().map((e: any) =>
        `<div class="dq-mkt-row"><div class="dq-mkt-title" style="color:#22c55e">${e.content}</div><div class="dq-mkt-meta">${e.agent} &mdash; ${new Date(e.timestamp).toLocaleTimeString()}</div></div>`
      ).join('');
    }
  }

  // Prediction markets from WorldMonitor (supplementary context)
  if (markets.length > 0) {
    html += '<div class="dq-mkt-section">POLYMARKET / KALSHI (LIVE)</div>';
    html += markets.slice(0, 8).map(m => {
      const yp = (m.yesPrice ?? m.yes_price ?? 0);
      const pct = typeof yp === 'number' && yp <= 1 ? Math.round(yp * 100) : Math.round(yp);
      const vol = m.volume ? (m.volume >= 1e6 ? `$${(m.volume/1e6).toFixed(1)}M` : m.volume >= 1e3 ? `$${(m.volume/1e3).toFixed(0)}K` : `$${m.volume}`) : '';
      return `<div class="dq-mkt-row">
        <div class="dq-mkt-title">${m.title || '?'}</div>
        <div class="dq-mkt-bar"><div class="dq-mkt-yes" style="width:${pct}%"><span>${pct}% YES</span></div></div>
        <div class="dq-mkt-meta">${vol ? `Vol: ${vol}` : ''} ${m.source || ''}</div>
      </div>`;
    }).join('');
  }

  // Stock/crypto quotes
  if (quotes.length > 0) {
    html += '<div class="dq-mkt-section">LIVE QUOTES</div>';
    html += '<div class="dq-quotes-grid">';
    html += quotes.map(q => {
      const chg = q.change ?? 0;
      const cls = chg >= 0 ? 'dq-positive' : 'dq-negative';
      const sign = chg >= 0 ? '+' : '';
      return `<div class="dq-quote"><span class="dq-quote-sym">${q.symbol}</span><span class="dq-quote-price">$${q.price?.toLocaleString() ?? '?'}</span><span class="dq-quote-chg ${cls}">${sign}${chg.toFixed(2)}%</span></div>`;
    }).join('');
    html += '</div>';
  }

  // Macro signals
  if (Object.keys(macroSignals).length > 0) {
    html += '<div class="dq-mkt-section">MACRO SIGNALS</div>';
    html += Object.entries(macroSignals).map(([k, v]: [string, any]) => {
      const status = typeof v === 'object' ? v.status : v;
      const cls = status === 'BULLISH' || status === 'RISK-ON' || status === 'GROWING' || status === 'STRONG' ? 'dq-positive' : 
                  status === 'BEARISH' || status === 'DEFENSIVE' || status === 'DECLINING' || status === 'SQUEEZE' ? 'dq-negative' : '';
      return `<div class="dq-macro-row"><span class="dq-macro-name">${k}</span><span class="dq-macro-val ${cls}">${status || '?'}</span></div>`;
    }).join('');
  }

  el.innerHTML = html || '<div class="dq-empty">Loading market data...</div>';
}

function renderPipeline() {
  const el = document.getElementById('dq-pipeline');
  if (!el) return;
  const cur = engine?.currentLayer || 0;
  el.innerHTML = LAYERS.map((name, i) => {
    const layer = i + 1;
    let cls = 'dq-pip-pending', icon = '\u25cb';
    if (cur > 0 && layer < cur) { cls = 'dq-pip-done'; icon = '\u2713'; }
    else if (layer === cur) { cls = 'dq-pip-active'; icon = '\u25cf'; }
    return `<div class="dq-pip ${cls}"><span class="dq-pip-icon">${icon}</span><span class="dq-pip-name">${name}</span></div>`;
  }).join('<span class="dq-pip-arrow">\u2192</span>');
}

function renderPortfolio() {
  const el = document.getElementById('dq-portfolio');
  if (!el) return;
  const positions = engine?.positions || [];
  const trades = engine?.trades || [];
  if (positions.length === 0 && trades.length === 0) {
    el.innerHTML = '<div class="dq-empty">No positions yet</div>';
    return;
  }
  const spark = pnlHistory.length >= 2 ? renderSparkline(pnlHistory, 200, 30) : '';
  const rows = positions.map((p: any) => {
    const cls = p.pnl >= 0 ? 'dq-positive' : 'dq-negative';
    const sign = p.pnl >= 0 ? '+' : '';
    return `<tr><td class="dq-pos-tk">${p.ticker}</td><td class="${p.side === 'long' ? 'dq-positive' : 'dq-negative'}">${p.side.toUpperCase()}</td><td>$${p.entryPrice.toFixed(2)}</td><td>$${p.currentPrice.toFixed(2)}</td><td class="${cls}">${sign}$${Math.abs(p.pnl).toFixed(2)}</td></tr>`;
  }).join('');
  el.innerHTML = `
    ${spark ? `<div class="dq-spark-row">${spark}</div>` : ''}
    ${positions.length > 0 ? `<table class="dq-port-table"><thead><tr><th>Ticker</th><th>Side</th><th>Entry</th><th>Current</th><th>P&L</th></tr></thead><tbody>${rows}</tbody></table>` : ''}
    <div class="dq-trade-count">${trades.length} trade(s)</div>
  `;
}

function renderSparkline(data: number[], w: number, h: number): string {
  if (data.length < 2) return '';
  const min = Math.min(...data), max = Math.max(...data), range = max - min || 1;
  const pts = data.map((v, i) => `${((i / (data.length - 1)) * w).toFixed(1)},${(h - ((v - min) / range) * h).toFixed(1)}`).join(' ');
  const color = (data[data.length - 1] ?? 0) >= (data[0] ?? 0) ? '#22c55e' : '#ef4444';
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" opacity="0.8"/></svg>`;
}

// ── 3D Force Graph ──────────────────────────────────────────────────────

function animate() {
  if (!canvas) { requestAnimationFrame(animate); return; }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  simulateForces();

  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  if (!dragNode) rotationAngle += 0.003;
  const cosR = Math.cos(rotationAngle), sinR = Math.sin(rotationAngle);

  const project = (n: AgentNode) => {
    const rx = n.x * cosR - n.z * sinR;
    const rz = n.x * sinR + n.z * cosR;
    const p = 600 / (600 + rz);
    return { x: W / 2 + rx * p, y: H / 2 + n.y * p, scale: p };
  };

  // Edges — visible, dynamic thickness based on distance
  for (const edge of edges) {
    const src = nodes.find(n => n.id === edge.source);
    const tgt = nodes.find(n => n.id === edge.target);
    if (!src || !tgt) continue;
    const p1 = project(src), p2 = project(tgt);
    const edgeLen = Math.sqrt((p2.x - p1.x) ** 2 + (p2.y - p1.y) ** 2);
    // Thicker when nodes are close, thinner when stretched
    const thickness = edge.active ? Math.max(1.5, 6 - edgeLen / 100) : Math.max(0.8, 3 - edgeLen / 150);
    const srcColor = GROUP_COLORS[src.group] || '#888';
    const tgtColor = GROUP_COLORS[tgt.group] || '#888';

    // Gradient edge colored by source→target groups
    const grad = ctx.createLinearGradient(p1.x, p1.y, p2.x, p2.y);
    if (edge.active) {
      grad.addColorStop(0, srcColor + 'aa');
      grad.addColorStop(1, tgtColor + 'aa');
    } else {
      grad.addColorStop(0, srcColor + '30');
      grad.addColorStop(1, tgtColor + '30');
    }

    ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y);
    ctx.strokeStyle = grad;
    ctx.lineWidth = thickness; ctx.stroke();

    // Multiple animated particles on active edges
    if (edge.active) {
      for (let pi = 0; pi < 3; pi++) {
        const t = ((Date.now() + pi * 600) % 1800) / 1800;
        const px = p1.x + (p2.x - p1.x) * t;
        const py = p1.y + (p2.y - p1.y) * t;
        ctx.beginPath(); ctx.arc(px, py, 3 + pi * 0.5, 0, Math.PI * 2);
        ctx.fillStyle = '#06b6d4'; ctx.globalAlpha = 1 - pi * 0.25; ctx.fill(); ctx.globalAlpha = 1;
      }
    } else {
      // Subtle single particle on inactive edges too
      const t = ((Date.now() + edges.indexOf(edge) * 500) % 4000) / 4000;
      const px = p1.x + (p2.x - p1.x) * t;
      const py = p1.y + (p2.y - p1.y) * t;
      ctx.beginPath(); ctx.arc(px, py, 1.5, 0, Math.PI * 2);
      ctx.fillStyle = srcColor + '40'; ctx.fill();
    }
  }

  // Nodes — bigger, with hover/drag highlight
  const projected = nodes.map(n => ({ node: n, ...project(n) })).sort((a, b) => a.scale - b.scale);
  for (const { node, x, y, scale } of projected) {
    const color = GROUP_COLORS[node.group] || '#888';
    const isHovered = hoveredNode === node;
    const isDragged = dragNode === node;
    const baseR = node.active ? 16 : 10;
    const radius = (isHovered || isDragged ? baseR + 4 : baseR) * scale;

    // Glow for active/hovered
    if (node.active || isHovered) {
      const glowR = radius + (isHovered ? 18 : 14);
      const grad = ctx.createRadialGradient(x, y, radius * 0.5, x, y, glowR);
      grad.addColorStop(0, color + '80'); grad.addColorStop(1, 'transparent');
      ctx.beginPath(); ctx.arc(x, y, glowR, 0, Math.PI * 2); ctx.fillStyle = grad; ctx.fill();
    }

    // Node body
    ctx.beginPath(); ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = node.active ? color : node.done ? color + '90' : '#333';
    ctx.fill();
    ctx.strokeStyle = (node.active || isHovered) ? '#fff' : color + '50';
    ctx.lineWidth = (node.active || isHovered) ? 2.5 : 1; ctx.stroke();

    // Label — always show, bigger font
    const label = node.id.replace(/([A-Z])/g, ' $1').trim();
    const fontSize = Math.max(10, Math.round(13 * scale));
    ctx.font = `${isHovered ? 'bold ' : ''}${fontSize}px monospace`;
    ctx.fillStyle = (node.active || isHovered) ? '#fff' : 'rgba(200,200,200,0.7)';
    ctx.textAlign = 'center';
    ctx.fillText(label, x, y + radius + 16);

    // Tooltip on hover
    if (isHovered) {
      const status = node.active ? 'ACTIVE' : node.done ? 'DONE' : 'WAITING';
      ctx.font = '10px monospace';
      ctx.fillStyle = '#06b6d4';
      ctx.fillText(`[${node.group.toUpperCase()}] ${status}`, x, y - radius - 8);
    }
  }

  requestAnimationFrame(animate);
}

function simulateForces() {
  // Skip forces on dragged node
  // Gentle centering
  for (const n of nodes) {
    if (n === dragNode) continue;
    n.vx -= n.x * 0.0005;
    n.vy -= n.y * 0.0005;
    n.vz -= n.z * 0.0003;
  }
  // Strong repulsion — keeps nodes well separated
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i]!, b = nodes[j]!;
      if (a === dragNode || b === dragNode) continue;
      const dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
      const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1;
      const f = 8000 / (dist * dist) * 0.015;
      a.vx += (dx/dist)*f; a.vy += (dy/dist)*f; a.vz += (dz/dist)*f;
      b.vx -= (dx/dist)*f; b.vy -= (dy/dist)*f; b.vz -= (dz/dist)*f;
    }
  }
  for (const edge of edges) {
    const src = nodes.find(n => n.id === edge.source), tgt = nodes.find(n => n.id === edge.target);
    if (!src || !tgt) continue;
    const dx = tgt.x - src.x, dy = tgt.y - src.y, dz = tgt.z - src.z;
    const dist = Math.sqrt(dx*dx + dy*dy + dz*dz) + 1;
    const f = (dist - 200) * 0.00006;
    src.vx += (dx/dist)*f; src.vy += (dy/dist)*f; src.vz += (dz/dist)*f;
    tgt.vx -= (dx/dist)*f; tgt.vy -= (dy/dist)*f; tgt.vz -= (dz/dist)*f;
  }
  for (const n of nodes) { n.vx *= 0.9; n.vy *= 0.9; n.vz *= 0.9; n.x += n.vx; n.y += n.vy; n.z += n.vz; }
}

// ── Start ───────────────────────────────────────────────────────────────
init();
