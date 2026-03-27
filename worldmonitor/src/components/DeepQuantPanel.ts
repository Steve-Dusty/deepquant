import { Panel } from './Panel';

interface AgentNode {
  id: string; group: string; layer: number; active: boolean; done: boolean;
  x: number; y: number; z: number; vx: number; vy: number; vz: number;
}
interface AgentEdge { source: string; target: string; active: boolean; }
interface DQPosition { ticker: string; side: string; entryPrice: number; currentPrice: number; quantity: number; pnl: number; score: number; thesis: string; }
interface DQEvent { timestamp: string; type: string; agent: string; content: string; }
interface DQState {
  timestamp: number; cycle: number; currentLayer: number; layerName: string;
  capital: number; initialCapital: number; totalPnl: number; goal: string;
  riskTolerance: string; tickers: string[]; positions: DQPosition[];
  trades: { ticker: string; action: string; price: number; quantity: number; timestamp: string }[];
  events: DQEvent[]; graph: { nodes: AgentNode[]; edges: AgentEdge[] }; activeAgents: string[];
}

const LAYER_NAMES = ['', 'Goal', 'Scan', 'Technical', 'Sentiment', 'Fundamental', 'Macro', 'Cross-Corr', 'Risk', "Devil's Adv", 'Strategy', 'Execution', 'Trade'];
const GROUP_COLORS: Record<string, string> = { plan: '#06b6d4', scan: '#f59e0b', analysis: '#22c55e', synthesis: '#8b5cf6', risk: '#ef4444', execution: '#3b82f6' };
const EVENT_COLORS: Record<string, string> = { agent_start: '#f59e0b', agent_done: '#22c55e', finding: '#06b6d4', trade_executed: '#22c55e', agent_error: '#ef4444', cycle_start: '#8b5cf6', cycle_complete: '#3b82f6', warning: '#f97316' };

export class DeepQuantPanel extends Panel {
  private canvas: HTMLCanvasElement | null = null;
  private animFrame = 0;
  private pollTimer: ReturnType<typeof setInterval> | null = null;
  private state: DQState | null = null;
  private nodes: AgentNode[] = [];
  private edges: AgentEdge[] = [];
  private rotationAngle = 0;
  private pnlHistory: number[] = [];

  constructor() {
    super({ id: 'deepquant', title: 'Deep Quant Agents', defaultRowSpan: 4, className: 'dq-panel' });
  }

  public startPolling(): void {
    this.renderSkeleton();
    this.pollTimer = setInterval(() => this.fetchState(), 2000);
    this.fetchState();
  }

  public override destroy(): void {
    if (this.pollTimer) clearInterval(this.pollTimer);
    if (this.animFrame) cancelAnimationFrame(this.animFrame);
    super.destroy();
  }

  private async fetchState(): Promise<void> {
    try {
      const r = await fetch('/api/deepquant-state');
      if (!r.ok) return;
      this.state = await r.json();
      if (this.state) {
        if (this.state.graph?.nodes) this.initGraph(this.state.graph.nodes, this.state.graph.edges);
        this.pnlHistory.push(this.state.totalPnl);
        if (this.pnlHistory.length > 60) this.pnlHistory.shift();
        this.renderDashboard();
      }
    } catch { if (!this.state) this.renderWaiting(); }
  }

  private initGraph(rawNodes: AgentNode[], rawEdges: AgentEdge[]): void {
    if (this.nodes.length === 0) {
      this.nodes = rawNodes.map((n, i) => {
        const angle = (i / rawNodes.length) * Math.PI * 2;
        const radius = 120 + (n.layer % 3) * 40;
        return { ...n, x: Math.cos(angle) * radius, y: Math.sin(angle) * radius, z: (n.layer - 6) * 25, vx: 0, vy: 0, vz: 0 };
      });
    } else {
      for (const raw of rawNodes) {
        const existing = this.nodes.find(n => n.id === raw.id);
        if (existing) { existing.active = raw.active; existing.done = raw.done; }
      }
    }
    this.edges = rawEdges;
  }

  private renderSkeleton(): void {
    this.setContent(`
      <div class="dq-root">
        <div class="dq-header">
          <div class="dq-brand"><span class="dq-logo">DQ</span><span class="dq-title">DEEP QUANT</span><span class="dq-badge">AGENTS</span></div>
          <div class="dq-stats" id="dq-stats"><span class="dq-stat-item">Connecting...</span></div>
        </div>
        <div class="dq-body">
          <div class="dq-left">
            <div class="dq-graph-container"><canvas id="dq-force-canvas" width="400" height="300"></canvas><div class="dq-graph-label">AGENT NETWORK</div></div>
            <div class="dq-pipeline" id="dq-pipeline"></div>
          </div>
          <div class="dq-right"><div class="dq-feed" id="dq-feed"><div class="dq-feed-empty">Waiting for engine...</div></div></div>
        </div>
        <div class="dq-portfolio" id="dq-portfolio"></div>
      </div>`);
    requestAnimationFrame(() => {
      this.canvas = this.getElement().querySelector('#dq-force-canvas') as HTMLCanvasElement;
      if (this.canvas) { this.resizeCanvas(); this.animate(); }
    });
  }

  private resizeCanvas(): void {
    if (!this.canvas) return;
    const rect = this.canvas.parentElement?.getBoundingClientRect();
    if (rect) { this.canvas.width = rect.width * (window.devicePixelRatio || 1); this.canvas.height = rect.height * (window.devicePixelRatio || 1); }
  }

  private renderWaiting(): void {
    const feed = this.getElement().querySelector('#dq-feed');
    if (feed) feed.innerHTML = '<div class="dq-feed-empty"><div class="dq-waiting-pulse"></div><div>Waiting for Deep Quant engine...</div><div class="dq-feed-hint">Start the engine to see live agent activity</div></div>';
  }

  private renderDashboard(): void {
    if (!this.state) return;
    const s = this.state;
    const el = this.getElement();

    const stats = el.querySelector('#dq-stats');
    if (stats) {
      const pnlSign = s.totalPnl >= 0 ? '+' : '';
      const pnlCls = s.totalPnl >= 0 ? 'dq-positive' : 'dq-negative';
      const pnlPct = s.initialCapital > 0 ? ((s.totalPnl / s.initialCapital) * 100).toFixed(1) : '0.0';
      stats.innerHTML = `
        <span class="dq-stat-item"><span class="dq-stat-label">CAPITAL</span><span class="dq-stat-value">$${s.capital.toLocaleString()}</span></span>
        <span class="dq-stat-item"><span class="dq-stat-label">P&L</span><span class="dq-stat-value ${pnlCls}">${pnlSign}$${Math.abs(s.totalPnl).toLocaleString()} (${pnlSign}${pnlPct}%)</span></span>
        <span class="dq-stat-item"><span class="dq-stat-label">CYCLE</span><span class="dq-stat-value">${s.cycle}</span></span>
        <span class="dq-stat-item"><span class="dq-stat-label">LAYER</span><span class="dq-stat-value">${s.layerName || 'Idle'}</span></span>
        <span class="dq-stat-item"><span class="dq-stat-label">TICKERS</span><span class="dq-stat-value">${s.tickers.join(', ') || '\u2014'}</span></span>`;
    }

    const pipeline = el.querySelector('#dq-pipeline');
    if (pipeline) {
      const steps = LAYER_NAMES.slice(1).map((name, i) => {
        const layer = i + 1;
        let cls = 'dq-step-pending', icon = '\u25cb';
        if (s.currentLayer > 0 && layer < s.currentLayer) { cls = 'dq-step-done'; icon = '\u2713'; }
        else if (layer === s.currentLayer) { cls = 'dq-step-active'; icon = '\u27f3'; }
        return `<span class="dq-step ${cls}" title="${name}"><span class="dq-step-icon">${icon}</span><span class="dq-step-name">${name}</span></span>`;
      }).join('');
      const pct = s.currentLayer > 0 ? Math.round((s.currentLayer / 12) * 100) : 0;
      pipeline.innerHTML = `<div class="dq-pipeline-bar"><div class="dq-pipeline-fill" style="width:${pct}%"></div></div><div class="dq-pipeline-steps">${steps}</div>`;
    }

    const feed = el.querySelector('#dq-feed');
    if (feed) {
      const events = [...s.events].reverse().slice(0, 30);
      feed.innerHTML = events.length === 0 ? '<div class="dq-feed-empty">No events yet</div>' : events.map(ev => {
        const time = ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '';
        const color = EVENT_COLORS[ev.type] || '#888';
        return `<div class="dq-event"><span class="dq-event-time">${time}</span><span class="dq-event-agent" style="color:${color}">${ev.agent}</span><span class="dq-event-content">${ev.content.slice(0, 80)}</span></div>`;
      }).join('');
    }

    const portfolio = el.querySelector('#dq-portfolio');
    if (portfolio) {
      if (s.positions.length === 0 && s.trades.length === 0) {
        portfolio.innerHTML = '<div class="dq-portfolio-empty">No positions \u2014 agents researching...</div>';
      } else {
        const spark = this.renderSparkline(this.pnlHistory, 120, 24);
        const rows = s.positions.map(p => {
          const pCls = p.pnl >= 0 ? 'dq-positive' : 'dq-negative';
          const pSign = p.pnl >= 0 ? '+' : '';
          const bar = Math.min(Math.max(p.score, 0), 100);
          return `<tr><td class="dq-pos-ticker">${p.ticker}</td><td class="${p.side === 'long' ? 'dq-long' : 'dq-short'}">${p.side.toUpperCase()}</td><td>$${p.entryPrice.toFixed(2)}</td><td>$${p.currentPrice.toFixed(2)}</td><td class="${pCls}">${pSign}$${Math.abs(p.pnl).toFixed(2)}</td><td><div class="dq-score-bar"><div class="dq-score-fill" style="width:${bar}%"></div></div></td></tr>`;
        }).join('');
        portfolio.innerHTML = `<div class="dq-portfolio-header"><span class="dq-section-title">PORTFOLIO</span><span class="dq-sparkline">${spark}</span></div>${s.positions.length > 0 ? `<table class="dq-positions-table"><thead><tr><th>Ticker</th><th>Side</th><th>Entry</th><th>Current</th><th>P&L</th><th>Score</th></tr></thead><tbody>${rows}</tbody></table>` : '<div class="dq-portfolio-empty">Agents analyzing</div>'}${s.trades.length > 0 ? `<div class="dq-trades-count">${s.trades.length} trade(s) executed</div>` : ''}`;
      }
    }
  }

  private renderSparkline(data: number[], width: number, height: number): string {
    if (data.length < 2) return '';
    const min = Math.min(...data); const max = Math.max(...data); const range = max - min || 1;
    const pts = data.map((v, i) => `${((i / (data.length - 1)) * width).toFixed(1)},${(height - ((v - min) / range) * height).toFixed(1)}`).join(' ');
    const color = (data[data.length - 1] ?? 0) >= (data[0] ?? 0) ? '#22c55e' : '#ef4444';
    return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" opacity="0.8"/></svg>`;
  }

  private animate = (): void => {
    if (!this.canvas) return;
    const ctx = this.canvas.getContext('2d');
    if (!ctx) return;
    this.simulateForces();
    const W = this.canvas.width; const H = this.canvas.height;
    ctx.clearRect(0, 0, W, H);
    this.rotationAngle += 0.003;
    const cosR = Math.cos(this.rotationAngle); const sinR = Math.sin(this.rotationAngle);
    const project = (n: AgentNode) => {
      const rx = n.x * cosR - n.z * sinR; const rz = n.x * sinR + n.z * cosR;
      const p = 500 / (500 + rz);
      return { x: W / 2 + rx * p, y: H / 2 + n.y * p, scale: p };
    };
    // Edges
    for (const edge of this.edges) {
      const src = this.nodes.find(n => n.id === edge.source); const tgt = this.nodes.find(n => n.id === edge.target);
      if (!src || !tgt) continue;
      const p1 = project(src); const p2 = project(tgt);
      ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y);
      ctx.strokeStyle = edge.active ? 'rgba(6,182,212,0.4)' : 'rgba(100,100,100,0.15)';
      ctx.lineWidth = edge.active ? 1.5 : 0.5; ctx.stroke();
      if (edge.active) {
        const t = (Date.now() % 2000) / 2000;
        ctx.beginPath(); ctx.arc(p1.x + (p2.x - p1.x) * t, p1.y + (p2.y - p1.y) * t, 2, 0, Math.PI * 2);
        ctx.fillStyle = '#06b6d4'; ctx.fill();
      }
    }
    // Nodes sorted by depth
    const projected = this.nodes.map(n => ({ node: n, ...project(n) }));
    projected.sort((a, b) => a.scale - b.scale);
    for (const { node, x, y, scale } of projected) {
      const color = GROUP_COLORS[node.group] || '#888';
      const radius = (node.active ? 8 : 5) * scale;
      if (node.active) {
        const grad = ctx.createRadialGradient(x, y, radius, x, y, radius + 6);
        grad.addColorStop(0, color + '60'); grad.addColorStop(1, 'transparent');
        ctx.beginPath(); ctx.arc(x, y, radius + 6, 0, Math.PI * 2); ctx.fillStyle = grad; ctx.fill();
      }
      ctx.beginPath(); ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fillStyle = node.active ? color : node.done ? color + '80' : '#333';
      ctx.fill(); ctx.strokeStyle = node.active ? '#fff' : color + '40'; ctx.lineWidth = node.active ? 1.5 : 0.5; ctx.stroke();
      if (scale > 0.6) {
        ctx.font = `${Math.round(9 * scale)}px monospace`;
        ctx.fillStyle = node.active ? '#fff' : 'rgba(200,200,200,0.5)';
        ctx.textAlign = 'center';
        ctx.fillText(node.id.replace(/([A-Z])/g, ' $1').trim().split(' ')[0]!, x, y + radius + 12);
      }
    }
    this.animFrame = requestAnimationFrame(this.animate);
  };

  private simulateForces(): void {
    for (const n of this.nodes) { n.vx -= n.x * 0.001; n.vy -= n.y * 0.001; n.vz -= n.z * 0.001; }
    for (let i = 0; i < this.nodes.length; i++) {
      for (let j = i + 1; j < this.nodes.length; j++) {
        const a = this.nodes[i]!; const b = this.nodes[j]!;
        const dx = a.x - b.x; const dy = a.y - b.y; const dz = a.z - b.z;
        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1;
        const f = 800 / (dist * dist) * 0.02;
        a.vx += (dx / dist) * f; a.vy += (dy / dist) * f; a.vz += (dz / dist) * f;
        b.vx -= (dx / dist) * f; b.vy -= (dy / dist) * f; b.vz -= (dz / dist) * f;
      }
    }
    for (const edge of this.edges) {
      const src = this.nodes.find(n => n.id === edge.source); const tgt = this.nodes.find(n => n.id === edge.target);
      if (!src || !tgt) continue;
      const dx = tgt.x - src.x; const dy = tgt.y - src.y; const dz = tgt.z - src.z;
      const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) + 1;
      const f = (dist - 80) * 0.00006;
      src.vx += (dx / dist) * f; src.vy += (dy / dist) * f; src.vz += (dz / dist) * f;
      tgt.vx -= (dx / dist) * f; tgt.vy -= (dy / dist) * f; tgt.vz -= (dz / dist) * f;
    }
    for (const n of this.nodes) {
      n.vx *= 0.9; n.vy *= 0.9; n.vz *= 0.9; n.x += n.vx; n.y += n.vy; n.z += n.vz;
    }
  }
}
