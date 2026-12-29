async function api(path, options={}) {
  const r = await fetch(path, options);
  const data = await r.json().catch(()=>({ok:false,error:'Bad server response'}));
  if (!data.ok) throw new Error(data.error || 'Request failed');
  return data;
}

async function connectBroker() {
  const msg = document.getElementById('connectMsg');
  msg.textContent = 'Connecting...';
  try {
    const data = await api('/api/connect', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        broker: document.getElementById('broker').value,
        server: document.getElementById('server').value,
        account: document.getElementById('account').value,
        password: document.getElementById('password').value,
      })
    });
    msg.textContent = `Connected. Account ${data.account_id}. Demo: ${data.demo}`;
  } catch(e) { msg.textContent = e.message; }
}

async function scanMarket() {
  const box = document.getElementById('signals');
  box.innerHTML = '<p class="muted">Scanning live candles...</p>';
  const syms = encodeURIComponent(document.getElementById('symbols').value);
  const tf = encodeURIComponent(document.getElementById('timeframe').value);
  try {
    const data = await api(`/api/signals?symbols=${syms}&timeframe=${tf}`);
    if (!data.signals.length) { box.innerHTML = '<p class="muted">No high-quality setup right now. That is a valid result.</p>'; return; }
    box.innerHTML = data.signals.map(s => `
      <div class="signal">
        <h3><span>${s.symbol}</span><span class="${s.direction==='BUY'?'buy':'sell'}">${s.direction}</span></h3>
        <div class="kv">
          <div><b>Entry</b>${s.entry}</div><div><b>SL</b>${s.stop_loss}</div><div><b>TP</b>${s.take_profit}</div>
          <div><b>R:R</b>${s.rr}</div><div><b>Confidence</b>${s.confidence}%</div><div><b>Timeframe</b>${s.timeframe}</div>
        </div>
        <p class="muted">Valid until ${s.valid_until}. Expected hold: ${s.expected_duration}.</p>
        <ul class="reasons">${s.reasons.map(r=>`<li>${r}</li>`).join('')}</ul>
      </div>`).join('');
  } catch(e) { box.innerHTML = `<p class="muted">${e.message}</p>`; }
}

async function startBot() {
  try {
    const data = await api('/api/bot/start', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        symbols: document.getElementById('symbols').value,
        timeframe: document.getElementById('timeframe').value,
        risk_pct: document.getElementById('risk').value,
        auto_trade: document.getElementById('autoTrade').checked,
      })
    });
    document.getElementById('botPill').textContent = 'Bot running';
    document.getElementById('botPill').classList.add('on');
    refreshStatus();
  } catch(e) { alert(e.message); }
}

async function stopBot() {
  await api('/api/bot/stop', {method:'POST'});
  document.getElementById('botPill').textContent = 'Bot stopped';
  document.getElementById('botPill').classList.remove('on');
}

async function refreshStatus() {
  try {
    const s = await api('/api/bot/status');
    const pill = document.getElementById('botPill');
    if (pill) { pill.textContent = s.running ? 'Bot running' : 'Bot stopped'; pill.classList.toggle('on', s.running); }
    const log = document.getElementById('botLog');
    if (log) log.textContent = s.log.length ? s.log.map(x=>`${x.time}  ${x.message}`).join('\n') : 'No activity yet.';
  } catch(e) {}
}

async function scanChart(ev) {
  ev.preventDefault();
  const status = document.getElementById('scanStatus');
  const result = document.getElementById('scanResult');
  status.textContent = 'Scanning...';
  const fd = new FormData(ev.target);
  try {
    const data = await api('/api/scan', {method:'POST', body:fd});
    const a = data.analysis;
    result.classList.remove('hidden');
    result.innerHTML = `<h2>${a.bias || 'WAIT'} ${a.symbol || ''}</h2>
      <div class="kv"><div><b>Entry</b>${a.entry ?? '-'}</div><div><b>SL</b>${a.stop_loss ?? '-'}</div>
      <div><b>TP</b>${a.take_profit ?? '-'}</div><div><b>R:R</b>${a.risk_reward ?? '-'}</div>
      <div><b>Confidence</b>${a.confidence ?? 0}%</div><div><b>Structure</b>${a.market_structure ?? '-'}</div></div>
      <ul class="reasons">${(a.reasons||[]).map(r=>`<li>${r}</li>`).join('')}</ul>
      <p class="warn">${a.invalidation || ''}</p>`;
    status.textContent = 'Done. Verify levels yourself before trading.';
  } catch(e) { status.textContent = e.message; }
}

async function loadNews() {
  const box = document.getElementById('newsList');
  box.innerHTML = '<p class="muted">Loading...</p>';
  try {
    const data = await api('/api/news');
    if (!data.events.length) { box.innerHTML = '<p class="muted">No events available.</p>'; return; }
    box.innerHTML = `<table><tr><th>Time</th><th>Currency</th><th>Event</th><th>Impact</th><th>Forecast</th><th>Previous</th></tr>
      ${data.events.map(e=>`<tr><td>${e.date||''}</td><td>${e.country||''}</td><td>${e.title||''}</td><td>${e.impact||''}</td><td>${e.forecast||''}</td><td>${e.previous||''}</td></tr>`).join('')}</table>`;
  } catch(e) { box.innerHTML = `<p class="muted">${e.message}</p>`; }
}

if (document.getElementById('newsList')) loadNews();
setInterval(refreshStatus, 10000);
refreshStatus();
