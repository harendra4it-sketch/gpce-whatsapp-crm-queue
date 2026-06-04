"""
dashboard_ui.py — Embedded HTML dashboard UI
A clean single-page dashboard served at /dashboard/
"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>GPCE Insurance — Agent Dashboard</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#f4f6f9;color:#1a2332}
  .topbar{background:#0f4c81;color:#fff;padding:14px 24px;display:flex;align-items:center;justify-content:space-between}
  .topbar h1{font-size:16px;font-weight:600}
  .topbar .badge{font-size:11px;background:rgba(255,255,255,0.2);padding:3px 10px;border-radius:20px}
  .container{max-width:1200px;margin:0 auto;padding:24px}
  .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:24px}
  .card{background:#fff;border-radius:10px;padding:18px;box-shadow:0 1px 4px rgba(0,0,0,.08)}
  .card-num{font-size:28px;font-weight:700;color:#0f4c81}
  .card-label{font-size:12px;color:#64748b;margin-top:4px}
  .tabs{display:flex;gap:4px;margin-bottom:16px;border-bottom:2px solid #e2e8f0;padding-bottom:0}
  .tab{padding:8px 18px;cursor:pointer;font-size:13px;font-weight:500;border-radius:6px 6px 0 0;color:#64748b;border:none;background:none}
  .tab.active{background:#0f4c81;color:#fff}
  .panel{display:none;background:#fff;border-radius:0 10px 10px 10px;padding:20px;box-shadow:0 1px 4px rgba(0,0,0,.08)}
  .panel.active{display:block}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th{text-align:left;padding:10px 12px;background:#f8fafc;color:#64748b;font-weight:500;border-bottom:1px solid #e2e8f0}
  td{padding:10px 12px;border-bottom:1px solid #f1f5f9;color:#374151}
  tr:hover td{background:#f8fafc}
  .badge-status{font-size:11px;padding:2px 8px;border-radius:20px;font-weight:500}
  .s-new{background:#e0f2fe;color:#0369a1}
  .s-interested{background:#dcfce7;color:#166534}
  .s-escalated{background:#fef3c7;color:#92400e}
  .s-converted{background:#d1fae5;color:#065f46}
  .input-row{display:flex;gap:10px;margin-bottom:14px}
  input,select,textarea{border:1px solid #d1d5db;border-radius:8px;padding:8px 12px;font-size:13px;font-family:inherit;outline:none;width:100%}
  input:focus,textarea:focus{border-color:#0f4c81}
  button{background:#0f4c81;color:#fff;border:none;border-radius:8px;padding:8px 18px;font-size:13px;font-weight:500;cursor:pointer}
  button:hover{background:#1a5a99}
  button.secondary{background:#f1f5f9;color:#374151}
  button.secondary:hover{background:#e2e8f0}
  .msg-box{max-height:320px;overflow-y:auto;border:1px solid #e2e8f0;border-radius:8px;padding:12px}
  .msg-row{margin-bottom:10px;display:flex;gap:8px}
  .msg-row.out{flex-direction:row-reverse}
  .msg-bubble{max-width:70%;padding:8px 12px;border-radius:12px;font-size:13px;line-height:1.5}
  .msg-row.in .msg-bubble{background:#f0f5fa;border-top-left-radius:3px}
  .msg-row.out .msg-bubble{background:#0f4c81;color:#fff;border-top-right-radius:3px}
  .msg-time{font-size:10px;color:#94a3b8;align-self:flex-end}
  #toast{position:fixed;bottom:24px;right:24px;background:#1e293b;color:#fff;padding:10px 18px;border-radius:8px;font-size:13px;display:none;z-index:999}
  .loading{text-align:center;color:#94a3b8;padding:30px;font-size:13px}
  .score-bar{height:6px;background:#e2e8f0;border-radius:3px;width:100px;display:inline-block;vertical-align:middle;margin-left:6px}
  .score-fill{height:6px;background:#0f4c81;border-radius:3px}
</style>
</head>
<body>

<div class="topbar">
  <h1>🛡️ GPCE Insurance — Agent Dashboard</h1>
  <div class="badge" id="worker-badge">● Loading...</div>
</div>

<div class="container">

  <!-- Analytics cards -->
  <div class="cards" id="analytics-cards">
    <div class="card"><div class="card-num" id="total-contacts">—</div><div class="card-label">Total Contacts</div></div>
    <div class="card"><div class="card-num" id="interested">—</div><div class="card-label">Interested</div></div>
    <div class="card"><div class="card-num" id="total-leads">—</div><div class="card-label">Total Leads</div></div>
    <div class="card"><div class="card-num" id="converted">—</div><div class="card-label">Converted</div></div>
    <div class="card"><div class="card-num" id="total-messages">—</div><div class="card-label">Messages</div></div>
    <div class="card"><div class="card-num" id="queue-depth">—</div><div class="card-label">Queue Depth</div></div>
  </div>

  <!-- Tabs -->
  <div class="tabs">
    <button class="tab active" onclick="showTab('contacts')">Contacts</button>
    <button class="tab" onclick="showTab('leads')">Leads</button>
    <button class="tab" onclick="showTab('conversation')">Conversation</button>
    <button class="tab" onclick="showTab('test')">Test AI</button>
    <button class="tab" onclick="showTab('queue')">Queue</button>
  </div>

  <!-- Contacts Panel -->
  <div class="panel active" id="tab-contacts">
    <div class="input-row">
      <select id="contact-status-filter" style="max-width:180px" onchange="loadContacts()">
        <option value="">All contacts</option>
        <option value="new">New</option>
        <option value="interested">Interested</option>
        <option value="escalated">Escalated</option>
        <option value="converted">Converted</option>
      </select>
      <button onclick="loadContacts()">Refresh</button>
    </div>
    <div id="contacts-table"><div class="loading">Loading contacts...</div></div>
  </div>

  <!-- Leads Panel -->
  <div class="panel" id="tab-leads">
    <div class="input-row">
      <select id="lead-stage-filter" style="max-width:180px" onchange="loadLeads()">
        <option value="">All leads</option>
        <option value="new">New</option>
        <option value="contacted">Contacted</option>
        <option value="qualified">Qualified</option>
        <option value="converted">Converted</option>
        <option value="lost">Lost</option>
      </select>
      <button onclick="loadLeads()">Refresh</button>
    </div>
    <div id="leads-table"><div class="loading">Loading leads...</div></div>
  </div>

  <!-- Conversation Panel -->
  <div class="panel" id="tab-conversation">
    <div class="input-row">
      <input id="conv-phone" placeholder="+91XXXXXXXXXX" type="text">
      <button onclick="loadConversation()">Load</button>
    </div>
    <div class="msg-box" id="conversation-box" style="min-height:200px">
      <div class="loading">Enter a phone number above to view conversation</div>
    </div>
    <div style="margin-top:12px">
      <div class="input-row">
        <input id="manual-msg" placeholder="Type a message to send manually as agent...">
        <button onclick="sendManual()">Send</button>
      </div>
    </div>
  </div>

  <!-- Test AI Panel -->
  <div class="panel" id="tab-test">
    <div class="input-row">
      <input id="test-phone" placeholder="Phone (e.g. test_1)" value="test_user" style="max-width:200px">
      <input id="test-msg" placeholder="Type your test message..." value="What health insurance plans do you have?">
      <button onclick="testAI()">Ask AI</button>
    </div>
    <div id="test-result" style="margin-top:12px;display:none">
      <div style="font-size:12px;color:#64748b;margin-bottom:6px">AI Response:</div>
      <div id="test-reply" style="background:#f0f5fa;border-radius:10px;padding:14px;font-size:13px;line-height:1.6;white-space:pre-wrap"></div>
    </div>
  </div>

  <!-- Queue Panel -->
  <div class="panel" id="tab-queue">
    <button onclick="loadQueue()" style="margin-bottom:14px">Refresh Queue Stats</button>
    <div id="queue-stats"><div class="loading">Loading...</div></div>
  </div>

</div>

<div id="toast"></div>

<script>
const API = '';  // same origin

function showTab(name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  event.target.classList.add('active');
  if (name === 'contacts') loadContacts();
  if (name === 'leads')    loadLeads();
  if (name === 'queue')    loadQueue();
}

function toast(msg, ms=2500) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.style.display = 'block';
  setTimeout(() => t.style.display = 'none', ms);
}

async function apiFetch(url, opts={}) {
  const resp = await fetch(API + url, {
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    ...opts
  });
  if (!resp.ok) throw new Error(await resp.text());
  return resp.json();
}

// ── Analytics ────────────────────────────────────────────
async function loadAnalytics() {
  try {
    const d = await apiFetch('/dashboard/analytics');
    document.getElementById('total-contacts').textContent = d.crm.total_contacts;
    document.getElementById('interested').textContent     = d.crm.interested;
    document.getElementById('total-leads').textContent    = d.crm.total_leads;
    document.getElementById('converted').textContent      = d.crm.converted;
    document.getElementById('total-messages').textContent = d.crm.total_messages;
    document.getElementById('queue-depth').textContent    = d.queue.depth;
    const badge = document.getElementById('worker-badge');
    badge.textContent = d.engine.running ? '● Worker Running' : '○ Worker Stopped';
    badge.style.background = d.engine.running ? 'rgba(74,222,128,0.3)' : 'rgba(248,113,113,0.3)';
  } catch(e) { console.error('Analytics error', e); }
}

// ── Contacts ─────────────────────────────────────────────
async function loadContacts() {
  const status = document.getElementById('contact-status-filter').value;
  const url    = '/dashboard/contacts' + (status ? '?status=' + status : '');
  const d      = await apiFetch(url);
  const rows   = d.contacts.map(c => `
    <tr onclick="loadConversationFor('${c.phone}')" style="cursor:pointer">
      <td>${c.phone}</td>
      <td>${c.name || '—'}</td>
      <td>${c.city || '—'}</td>
      <td>${c.interest || '—'}</td>
      <td><span class="badge-status s-${c.status||'new'}">${c.status||'new'}</span></td>
      <td>${c.lead_score||0}
        <div class="score-bar"><div class="score-fill" style="width:${c.lead_score||0}%"></div></div>
      </td>
      <td>${c.message_count||0}</td>
      <td>${(c.last_seen||'').split('T')[0]||'—'}</td>
    </tr>`).join('');
  document.getElementById('contacts-table').innerHTML = `
    <table>
      <tr><th>Phone</th><th>Name</th><th>City</th><th>Interest</th><th>Status</th><th>Score</th><th>Msgs</th><th>Last Seen</th></tr>
      ${rows || '<tr><td colspan="8" style="text-align:center;color:#94a3b8;padding:20px">No contacts found</td></tr>'}
    </table>`;
}

// ── Leads ─────────────────────────────────────────────────
async function loadLeads() {
  const stage = document.getElementById('lead-stage-filter').value;
  const url   = '/dashboard/leads' + (stage ? '?stage=' + stage : '');
  const d     = await apiFetch(url);
  const rows  = d.leads.map(l => `
    <tr>
      <td>#${l.id}</td><td>${l.phone}</td>
      <td>${l.name||'—'}</td><td>${l.city||'—'}</td>
      <td>${l.interest||'—'}</td>
      <td><span class="badge-status s-${l.stage}">${l.stage}</span></td>
      <td>${l.lead_score||0}</td>
      <td>${(l.created_at||'').split('T')[0]}</td>
    </tr>`).join('');
  document.getElementById('leads-table').innerHTML = `
    <table>
      <tr><th>ID</th><th>Phone</th><th>Name</th><th>City</th><th>Interest</th><th>Stage</th><th>Score</th><th>Date</th></tr>
      ${rows || '<tr><td colspan="8" style="text-align:center;color:#94a3b8;padding:20px">No leads found</td></tr>'}
    </table>`;
}

// ── Conversation ──────────────────────────────────────────
function loadConversationFor(phone) {
  document.getElementById('conv-phone').value = phone;
  showTab('conversation');
  loadConversation();
}

async function loadConversation() {
  const phone = document.getElementById('conv-phone').value.trim();
  if (!phone) return;
  const d   = await apiFetch('/dashboard/conversations/' + encodeURIComponent(phone));
  const box = document.getElementById('conversation-box');
  if (!d.history.length) {
    box.innerHTML = '<div class="loading">No messages yet for this contact.</div>';
    return;
  }
  box.innerHTML = d.history.map(m => `
    <div class="msg-row ${m.direction === 'inbound' ? 'in' : 'out'}">
      <div class="msg-bubble">${escHtml(m.body)}</div>
      <div class="msg-time">${(m.created_at||'').replace('T',' ').slice(0,16)}</div>
    </div>`).join('');
  box.scrollTop = box.scrollHeight;
}

async function sendManual() {
  const phone = document.getElementById('conv-phone').value.trim();
  const msg   = document.getElementById('manual-msg').value.trim();
  if (!phone || !msg) { toast('Enter phone and message'); return; }
  await apiFetch('/dashboard/message/send', {
    method: 'POST',
    body: JSON.stringify({ phone, message: msg })
  });
  document.getElementById('manual-msg').value = '';
  toast('Message sent ✅');
  loadConversation();
}

// ── Test AI ───────────────────────────────────────────────
async function testAI() {
  const phone = document.getElementById('test-phone').value.trim();
  const msg   = document.getElementById('test-msg').value.trim();
  if (!msg) return;
  document.getElementById('test-result').style.display = 'none';
  document.getElementById('test-reply').textContent = 'Thinking...';
  document.getElementById('test-result').style.display = 'block';
  const d = await apiFetch('/dashboard/test/ai', {
    method: 'POST',
    body: JSON.stringify({ phone, message: msg })
  });
  document.getElementById('test-reply').textContent = d.reply;
}

// ── Queue ─────────────────────────────────────────────────
async function loadQueue() {
  const d = await apiFetch('/dashboard/queue/stats');
  document.getElementById('queue-stats').innerHTML = `
    <div class="card" style="max-width:400px">
      <div><strong>Backend:</strong> ${d.stats.backend}</div>
      <div><strong>Queue depth:</strong> ${d.depth}</div>
      <div><strong>Processed:</strong> ${d.stats.processed}</div>
      <div><strong>Failed:</strong> ${d.stats.failed}</div>
      <div><strong>DLQ count:</strong> ${d.stats.dlq_count}</div>
      ${d.dlq.length ? '<div style="margin-top:10px"><strong>Dead Letter Queue:</strong><pre style="font-size:11px;margin-top:6px;overflow:auto;max-height:200px">' + JSON.stringify(d.dlq, null, 2) + '</pre></div>' : ''}
    </div>`;
}

function escHtml(t) {
  return (t||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\n/g,'<br>');
}

// Init
loadAnalytics();
loadContacts();
setInterval(loadAnalytics, 15000);
</script>
</body>
</html>"""
