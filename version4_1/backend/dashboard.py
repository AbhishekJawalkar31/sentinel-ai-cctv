from __future__ import annotations

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>SENTINEL AI — Live Incident Dashboard</title>
  <link rel="preconnect" href="https://fonts.googleapis.com"/>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet"/>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
      --bg-deep:    #04040f;
      --bg-card:    rgba(14, 14, 36, 0.92);
      --bg-row-alt: rgba(99, 102, 241, 0.04);
      --border:     rgba(99, 102, 241, 0.22);
      --indigo:     #6366f1;
      --violet:     #8b5cf6;
      --text:       #e2e8f0;
      --muted:      #64748b;
      --subtle:     #1e293b;
    }

    html, body {
      min-height: 100vh;
      background: var(--bg-deep);
      color: var(--text);
      font-family: 'Inter', sans-serif;
      font-size: 14px;
    }

    body {
      background-image:
        radial-gradient(ellipse 80% 50% at 20% 0%, rgba(99,102,241,0.12) 0%, transparent 60%),
        radial-gradient(ellipse 60% 40% at 80% 100%, rgba(139,92,246,0.1) 0%, transparent 55%);
    }

    /* ── TOP NAV ── */
    .topnav {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 14px 32px;
      background: rgba(10,10,28,0.85);
      backdrop-filter: blur(16px);
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 100;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand-icon {
      width: 36px; height: 36px;
      background: linear-gradient(135deg, var(--indigo), var(--violet));
      border-radius: 10px;
      display: flex; align-items: center; justify-content: center;
      font-size: 18px;
      box-shadow: 0 0 18px rgba(99,102,241,0.5);
    }
    .brand-title {
      font-size: 1rem;
      font-weight: 800;
      letter-spacing: 0.06em;
      color: #fff;
    }
    .brand-sub {
      font-size: 0.68rem;
      color: var(--indigo);
      letter-spacing: 0.12em;
      text-transform: uppercase;
    }
    .nav-right {
      display: flex;
      align-items: center;
      gap: 16px;
    }
    .live-dot {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 0.75rem;
      color: #4ade80;
      font-weight: 600;
    }
    .live-dot::before {
      content: '';
      width: 8px; height: 8px;
      border-radius: 50%;
      background: #4ade80;
      box-shadow: 0 0 8px #4ade80;
      animation: pulse 1.6s ease-in-out infinite;
    }
    @keyframes pulse {
      0%, 100% { opacity: 1; transform: scale(1); }
      50%       { opacity: 0.5; transform: scale(0.85); }
    }
    .refresh-btn {
      background: linear-gradient(135deg, var(--indigo), var(--violet));
      color: #fff;
      border: none;
      border-radius: 8px;
      padding: 8px 18px;
      font-family: 'Inter', sans-serif;
      font-size: 0.78rem;
      font-weight: 600;
      cursor: pointer;
      transition: opacity 0.2s, transform 0.15s;
      letter-spacing: 0.04em;
    }
    .refresh-btn:hover { opacity: 0.88; transform: translateY(-1px); }
    .refresh-btn:active { transform: translateY(0); }

    /* ── MAIN LAYOUT ── */
    .container {
      max-width: 1400px;
      margin: 0 auto;
      padding: 28px 32px 60px;
    }

    /* ── STAT CARDS ── */
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
      margin-bottom: 28px;
    }
    @media (max-width: 900px) { .stats-grid { grid-template-columns: repeat(2, 1fr); } }
    .stat-card {
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 22px;
      backdrop-filter: blur(12px);
      transition: transform 0.2s, box-shadow 0.2s;
    }
    .stat-card:hover { transform: translateY(-2px); box-shadow: 0 8px 28px rgba(99,102,241,0.18); }
    .stat-label {
      font-size: 0.68rem;
      font-weight: 700;
      letter-spacing: 0.12em;
      color: var(--muted);
      text-transform: uppercase;
      margin-bottom: 8px;
    }
    .stat-value {
      font-size: 1.8rem;
      font-weight: 800;
      line-height: 1;
      background: linear-gradient(135deg, #e2e8f0, var(--indigo));
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
    }
    .stat-sub {
      font-size: 0.72rem;
      color: var(--muted);
      margin-top: 5px;
    }

    /* ── TABLE CARD ── */
    .table-card {
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 16px;
      overflow: hidden;
      box-shadow: 0 12px 48px rgba(0,0,0,0.45), 0 0 0 1px rgba(99,102,241,0.08);
      backdrop-filter: blur(16px);
    }
    .table-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 18px 24px 16px;
      border-bottom: 1px solid var(--border);
      background: linear-gradient(90deg, rgba(99,102,241,0.12), rgba(139,92,246,0.06));
    }
    .table-title {
      font-size: 1rem;
      font-weight: 700;
      color: #fff;
    }
    .table-title span { color: var(--indigo); }
    .table-meta {
      font-size: 0.72rem;
      color: var(--muted);
      margin-top: 2px;
    }
    .search-wrap {
      display: flex;
      gap: 10px;
      align-items: center;
    }
    .search-box {
      background: rgba(255,255,255,0.06);
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 8px;
      padding: 7px 14px;
      color: var(--text);
      font-family: 'Inter', sans-serif;
      font-size: 0.8rem;
      outline: none;
      width: 220px;
      transition: border-color 0.2s;
    }
    .search-box::placeholder { color: var(--muted); }
    .search-box:focus { border-color: var(--indigo); }

    /* ── TABLE ── */
    .scroll-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.82rem;
    }
    thead tr {
      background: rgba(99,102,241,0.1);
      border-bottom: 2px solid rgba(99,102,241,0.3);
    }
    th {
      padding: 11px 16px;
      text-align: left;
      font-size: 0.68rem;
      font-weight: 700;
      letter-spacing: 0.12em;
      color: #818cf8;
      text-transform: uppercase;
      white-space: nowrap;
      user-select: none;
      cursor: pointer;
    }
    th:hover { color: var(--text); }
    tbody tr {
      border-bottom: 1px solid rgba(255,255,255,0.04);
      transition: background 0.15s;
    }
    tbody tr:nth-child(even) { background: var(--bg-row-alt); }
    tbody tr:hover { background: rgba(99,102,241,0.09); }
    td { padding: 11px 16px; vertical-align: middle; }

    /* ── ID PILL ── */
    .id-pill {
      background: rgba(99,102,241,0.18);
      color: #818cf8;
      border-radius: 6px;
      padding: 2px 9px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.75rem;
      font-weight: 600;
    }

    /* ── TIMESTAMP ── */
    .ts {
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.73rem;
      color: var(--muted);
      white-space: nowrap;
    }

    /* ── CAMERA ── */
    .cam-chip {
      background: rgba(255,255,255,0.05);
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 6px;
      padding: 3px 9px;
      font-size: 0.75rem;
      font-weight: 600;
      color: #cbd5e1;
      white-space: nowrap;
    }

    /* ── THREAT BADGE ── */
    .threat-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 11px;
      border-radius: 20px;
      font-size: 0.73rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      white-space: nowrap;
      border: 1px solid;
    }

    /* ── CONFIDENCE BAR ── */
    .conf-wrap {
      display: flex;
      align-items: center;
      gap: 9px;
      min-width: 110px;
    }
    .conf-track {
      flex: 1;
      height: 6px;
      background: rgba(255,255,255,0.07);
      border-radius: 6px;
      overflow: hidden;
    }
    .conf-fill {
      height: 100%;
      border-radius: 6px;
      transition: width 0.6s ease;
    }
    .conf-pct {
      font-size: 0.78rem;
      font-weight: 700;
      min-width: 36px;
      text-align: right;
      font-family: 'JetBrains Mono', monospace;
    }

    /* ── STATUS CHIP ── */
    .status-chip {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 11px;
      border-radius: 20px;
      font-size: 0.7rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      border: 1px solid;
      white-space: nowrap;
    }

    /* ── EXPLANATION ── */
    .expl {
      color: var(--muted);
      font-size: 0.73rem;
      line-height: 1.5;
      max-width: 280px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      cursor: default;
    }

    /* ── TABLE FOOTER ── */
    .table-footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 12px 24px;
      border-top: 1px solid var(--border);
      background: rgba(99,102,241,0.05);
    }
    .footer-count { font-size: 0.72rem; color: var(--muted); }
    .footer-brand {
      font-size: 0.7rem;
      color: var(--indigo);
      font-weight: 600;
      letter-spacing: 0.06em;
    }

    /* ── EMPTY STATE ── */
    .empty-state {
      text-align: center;
      padding: 60px 20px;
      color: var(--muted);
    }
    .empty-state .icon { font-size: 3rem; margin-bottom: 14px; }
    .empty-state h3 { font-size: 1rem; color: #94a3b8; margin-bottom: 6px; }

    /* ── AUTO-REFRESH TIMER ── */
    .timer-bar {
      height: 3px;
      background: linear-gradient(90deg, var(--indigo), var(--violet));
      width: 100%;
      transform-origin: left;
      animation: shrink 30s linear infinite;
    }
    @keyframes shrink {
      from { transform: scaleX(1); }
      to   { transform: scaleX(0); }
    }
    .timer-label {
      font-size: 0.68rem;
      color: var(--muted);
      padding: 4px 24px 10px;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .timer-label span { color: var(--indigo); font-weight: 600; }

    /* ── TOAST ── */
    .toast {
      position: fixed;
      bottom: 24px; right: 24px;
      background: rgba(14,14,36,0.96);
      border: 1px solid rgba(99,102,241,0.4);
      border-radius: 10px;
      padding: 12px 20px;
      font-size: 0.8rem;
      color: #4ade80;
      font-weight: 600;
      box-shadow: 0 8px 32px rgba(0,0,0,0.4);
      display: none;
      animation: slideIn 0.3s ease;
    }
    @keyframes slideIn {
      from { transform: translateY(20px); opacity: 0; }
      to   { transform: translateY(0);    opacity: 1; }
    }
  </style>
</head>
<body>

<!-- TOP NAV -->
<nav class="topnav">
  <div class="brand">
    <div class="brand-icon">🛡️</div>
    <div>
      <div class="brand-title">SENTINEL AI</div>
      <div class="brand-sub">Surveillance Incident Dashboard</div>
    </div>
  </div>
  <div class="nav-right">
    <button class="refresh-btn" id="phoneBtn" style="background:rgba(37,211,102,0.12); border-color:rgba(37,211,102,0.4); color:#4ade80;" onclick="promptGuardPhone()">📱 &nbsp;<span id="guardPhoneNav">WhatsApp: Loading...</span></button>
    <div class="live-dot">LIVE</div>
    <button class="refresh-btn" onclick="loadIncidents()">⟳ &nbsp;Refresh</button>
  </div>
</nav>

<div class="container">

  <!-- STAT CARDS -->
  <div class="stats-grid" id="stats">
    <div class="stat-card">
      <div class="stat-label">Total Incidents</div>
      <div class="stat-value" id="s-total">—</div>
      <div class="stat-sub">in database</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Unresolved</div>
      <div class="stat-value" id="s-unresolved" style="background:linear-gradient(135deg,#fde047,#f97316);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;">—</div>
      <div class="stat-sub">need attention</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Avg Confidence</div>
      <div class="stat-value" id="s-conf" style="background:linear-gradient(135deg,#60a5fa,#8b5cf6);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;">—</div>
      <div class="stat-sub">detection score</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Top Threat</div>
      <div class="stat-value" id="s-top" style="font-size:1.1rem; background:linear-gradient(135deg,#f87171,#ec4899);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;">—</div>
      <div class="stat-sub">most detected type</div>
    </div>
  </div>

  <!-- TABLE CARD -->
  <div class="table-card">
    <div class="table-header">
      <div>
        <div class="table-title">⚠ <span>Live</span> Incident Log</div>
        <div class="table-meta" id="last-updated">Loading…</div>
      </div>
      <div class="search-wrap">
        <input class="search-box" type="text" id="search-box" placeholder="🔍  Search by camera, threat…" oninput="filterTable()"/>
      </div>
    </div>

    <!-- Auto-refresh bar -->
    <div class="timer-bar" id="timer-bar"></div>
    <div class="timer-label">⟳ &nbsp;Auto-refreshing every <span>30s</span></div>

    <div class="scroll-wrap">
      <table>
        <thead>
          <tr>
            <th onclick="sortTable(0)">ID ↕</th>
            <th onclick="sortTable(1)">Timestamp ↕</th>
            <th onclick="sortTable(2)">Camera</th>
            <th onclick="sortTable(3)">Threat Type ↕</th>
            <th onclick="sortTable(4)">Confidence ↕</th>
            <th onclick="sortTable(5)">Status</th>
            <th>AI Explanation</th>
          </tr>
        </thead>
        <tbody id="tbody">
          <tr><td colspan="7"><div class="empty-state"><div class="icon">⏳</div><h3>Fetching incidents…</h3></div></td></tr>
        </tbody>
      </table>
    </div>

    <div class="table-footer">
      <div class="footer-count" id="footer-count">—</div>
      <div class="footer-brand">🔒 SENTINEL AI · FASTAPI + SQLITE</div>
    </div>
  </div>

</div>

<!-- TOAST -->
<div class="toast" id="toast">✅ Database refreshed</div>

<script>
  const THREAT_COLORS = {
    fight:     { bg: 'rgba(239,68,68,0.15)',   border: 'rgba(239,68,68,0.5)',   text: '#f87171',  icon: '🥊' },
    fighting:  { bg: 'rgba(239,68,68,0.15)',   border: 'rgba(239,68,68,0.5)',   text: '#f87171',  icon: '🥊' },
    flee:      { bg: 'rgba(249,115,22,0.15)',  border: 'rgba(249,115,22,0.5)',  text: '#fb923c',  icon: '🏃' },
    intrusion: { bg: 'rgba(59,130,246,0.15)',  border: 'rgba(59,130,246,0.5)',  text: '#60a5fa',  icon: '🚨' },
    collapse:  { bg: 'rgba(236,72,153,0.15)',  border: 'rgba(236,72,153,0.5)',  text: '#f472b6',  icon: '💊' },
    fall:      { bg: 'rgba(236,72,153,0.15)',  border: 'rgba(236,72,153,0.5)',  text: '#f472b6',  icon: '🩹' },
    loiter:    { bg: 'rgba(245,158,11,0.15)',  border: 'rgba(245,158,11,0.5)',  text: '#fbbf24',  icon: '👁' },
    abandoned: { bg: 'rgba(139,92,246,0.15)',  border: 'rgba(139,92,246,0.5)', text: '#a78bfa',  icon: '📦' },
  };

  const STATUS_STYLES = {
    'unresolved':    { bg: 'rgba(253,224,71,0.12)',  border: 'rgba(253,224,71,0.4)',  text: '#fde047', dot: '🟡' },
    'under review':  { bg: 'rgba(96,165,250,0.12)',  border: 'rgba(96,165,250,0.4)',  text: '#60a5fa', dot: '🔵' },
    'resolved':      { bg: 'rgba(74,222,128,0.12)',  border: 'rgba(74,222,128,0.4)',  text: '#4ade80', dot: '🟢' },
    'false positive':{ bg: 'rgba(148,163,184,0.12)', border: 'rgba(148,163,184,0.4)', text: '#94a3b8', dot: '⚪' },
  };

  let allData = [];
  let sortCol = 0, sortAsc = false;

  function threatStyle(t) {
    const tl = t.toLowerCase();
    for (const [key, val] of Object.entries(THREAT_COLORS)) {
      if (tl.includes(key)) return val;
    }
    return { bg: 'rgba(167,139,250,0.15)', border: 'rgba(167,139,250,0.5)', text: '#a78bfa', icon: '⚠' };
  }

  function statusStyle(s) {
    return STATUS_STYLES[s.toLowerCase()] || { bg: 'rgba(100,116,139,0.12)', border: 'rgba(100,116,139,0.4)', text: '#94a3b8', dot: '⚫' };
  }

  function confColor(pct) {
    if (pct >= 80) return { fill: '#ef4444', glow: 'rgba(239,68,68,0.5)' };
    if (pct >= 60) return { fill: '#f97316', glow: 'rgba(249,115,22,0.5)' };
    if (pct >= 40) return { fill: '#f59e0b', glow: 'rgba(245,158,11,0.5)' };
    return { fill: '#4ade80', glow: 'rgba(74,222,128,0.4)' };
  }

  function renderRow(r) {
    const ts_style = threatStyle(r.threat_type);
    const ss = statusStyle(r.status);
    const pct = Math.round(r.confidence_score * 100);
    const cc = confColor(pct);
    const ts = r.timestamp.substring(0, 19).replace('T', ' ');
    const expl = r.threat_explanation.length > 85
      ? r.threat_explanation.substring(0, 85) + '…'
      : r.threat_explanation;

    return `<tr>
      <td><span class="id-pill">#${r.id}</span></td>
      <td><span class="ts">${ts}</span></td>
      <td><span class="cam-chip">📷 ${r.camera_id}</span></td>
      <td>
        <span class="threat-badge" style="background:${ts_style.bg}; border-color:${ts_style.border}; color:${ts_style.text};">
          ${ts_style.icon} ${r.threat_type}
        </span>
      </td>
      <td>
        <div class="conf-wrap">
          <div class="conf-track">
            <div class="conf-fill" style="width:${pct}%; background:${cc.fill}; box-shadow:0 0 8px ${cc.glow};"></div>
          </div>
          <span class="conf-pct" style="color:${cc.fill};">${pct}%</span>
        </div>
      </td>
      <td>
        <span class="status-chip" style="background:${ss.bg}; border-color:${ss.border}; color:${ss.text};">
          ${ss.dot} ${r.status}
        </span>
      </td>
      <td><div class="expl" title="${r.threat_explanation}">${expl}</div></td>
    </tr>`;
  }

  function renderStats(data) {
    document.getElementById('s-total').textContent = data.length;
    const unresolved = data.filter(r => r.status.toLowerCase() === 'unresolved').length;
    document.getElementById('s-unresolved').textContent = unresolved;
    const avgConf = data.length ? Math.round(data.reduce((a, r) => a + r.confidence_score, 0) / data.length * 100) : 0;
    document.getElementById('s-conf').textContent = avgConf + '%';
    // Top threat type
    const freq = {};
    data.forEach(r => { freq[r.threat_type] = (freq[r.threat_type] || 0) + 1; });
    const top = Object.entries(freq).sort((a,b) => b[1]-a[1])[0];
    document.getElementById('s-top').textContent = top ? top[0] : '—';
  }

  function filterTable() {
    const q = document.getElementById('search-box').value.toLowerCase();
    const filtered = allData.filter(r =>
      r.camera_id.toLowerCase().includes(q) ||
      r.threat_type.toLowerCase().includes(q) ||
      r.status.toLowerCase().includes(q) ||
      r.threat_explanation.toLowerCase().includes(q)
    );
    renderTbody(filtered);
  }

  function sortTable(col) {
    if (sortCol === col) sortAsc = !sortAsc;
    else { sortCol = col; sortAsc = true; }
    const keys = ['id', 'timestamp', 'camera_id', 'threat_type', 'confidence_score', 'status'];
    const key = keys[col];
    allData.sort((a, b) => {
      const av = a[key], bv = b[key];
      return sortAsc ? (av > bv ? 1 : -1) : (av < bv ? 1 : -1);
    });
    filterTable();
  }

  function renderTbody(data) {
    const tbody = document.getElementById('tbody');
    if (!data.length) {
      tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state">
        <div class="icon">🔍</div>
        <h3>No matching incidents found</h3>
        <p>Try adjusting your search, or run analysis in SENTINEL AI.</p>
      </div></td></tr>`;
      document.getElementById('footer-count').textContent = '0 incidents';
      return;
    }
    tbody.innerHTML = data.map(renderRow).join('');
    document.getElementById('footer-count').textContent =
      `Showing ${data.length} incident${data.length !== 1 ? 's' : ''} · Sorted newest first`;
  }

  function showToast() {
    const t = document.getElementById('toast');
    t.style.display = 'block';
    setTimeout(() => { t.style.display = 'none'; }, 2200);
  }

  async function loadIncidents(silent = false) {
    try {
      const resp = await fetch('/api/incidents/recent?limit=50');
      if (!resp.ok) throw new Error('API error');
      allData = await resp.json();
      renderStats(allData);
      filterTable();
      const now = new Date();
      document.getElementById('last-updated').textContent =
        `Last updated: ${now.toLocaleDateString()} ${now.toLocaleTimeString()} · ${allData.length} total records`;
      if (!silent) showToast();
      // Reset auto-refresh bar
      const bar = document.getElementById('timer-bar');
      bar.style.animation = 'none';
      bar.offsetHeight; // reflow
      bar.style.animation = 'shrink 30s linear infinite';
    } catch(e) {
      document.getElementById('tbody').innerHTML = `<tr><td colspan="7"><div class="empty-state">
        <div class="icon">🔌</div>
        <h3>Backend Offline</h3>
        <p>Cannot reach the SENTINEL AI backend API. Ensure it is running on port 8000.</p>
      </div></td></tr>`;
    }
  }

  async function fetchGuardPhone() {
    try {
      const resp = await fetch('/api/config/phone');
      if (resp.ok) {
        const data = await resp.json();
        const el = document.getElementById('guardPhoneNav');
        if (data.active_guard_phone) {
          el.textContent = 'WhatsApp: ' + data.active_guard_phone;
        } else {
          el.textContent = 'WhatsApp: Not Set (Click)';
        }
      }
    } catch(e) {}
  }

  async function promptGuardPhone() {
    const el = document.getElementById('guardPhoneNav');
    const current = el ? el.textContent.replace('WhatsApp: ', '') : '';
    const defaultVal = current.includes('Not') || current.includes('Loading') ? '+91' : current;
    const phone = prompt('Enter Guard WhatsApp Phone Number with Country Code (e.g., +919876543210):', defaultVal);
    if (phone && phone.trim()) {
      try {
        const resp = await fetch('/api/config/phone', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({phone_number: phone.trim()})
        });
        if (resp.ok) {
          document.getElementById('guardPhoneNav').textContent = 'WhatsApp: ' + phone.trim();
          showToast();
        }
      } catch(e) {
        alert('Failed to update phone number: ' + e);
      }
    }
  }

  fetchGuardPhone();
  loadIncidents(true);

  setInterval(() => {
    loadIncidents(true);
    fetchGuardPhone();
  }, 30000);
</script>
</body>
</html>"""
