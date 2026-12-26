const $ = id => document.getElementById(id);
const safe = value => String(value).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
let state, selected = '01', busy = false;
const label = code => safe(state.routes[code].label);
const order = ['Recall', 'Checked', 'Revised', 'Booked', 'Keep'];
const rank = t => order.indexOf(t.status);
const ticketOrder = () => [...state.tickets].sort((a,b) => rank(a)-rank(b));
const options = () => Object.keys(state.routes).map(k => '<option value="'+safe(k)+'">'+label(k)+'</option>').join('');
const current = () => state.tickets.find(t => t.id === selected);
const tone = t => t.status === 'Recall' ? 'danger' : t.status === 'Revised' ? 'good' : '';

function render() {
  const incident = state.incident;
  const pending = state.tickets.filter(t => t.status === 'Recall');
  $('mode').textContent = state.mode;
  $('audit').hidden = false;
  if (!incident) {
    $('notice').innerHTML = '<div class="bar"><h1>Report a closure</h1><form id="closure">' +
      '<label>Route<select name="route">'+options()+'</select></label>' +
      '<label>From<input name="start" type="time" required value="18:00"></label>' +
      '<label>Until<input name="end" type="time" required value="21:00"></label>' +
      '<button class="primary">Confirm closure</button></form></div>';
  } else {
    const headline = pending.length ? pending.length+' '+(pending.length===1?'guest needs':'guests need')+' a new route' : 'All routes checked';
    $('notice').innerHTML = '<div class="bar"><h1 class="'+(pending.length?'danger':'good')+'">'+headline+'</h1>' +
      '<h2>'+label(incident.route)+' closed · '+safe(incident.start)+' to '+safe(incident.end)+'</h2></div>';
  }
  $('list').innerHTML = '<div class="line"><h2>Guest list</h2><small>'+state.tickets.length+' parties</small></div>' +
    ticketOrder().map(t => '<button class="row" data-id="'+safe(t.id)+'" aria-pressed="'+(t.id===selected)+'">'+
      '<time>'+safe(t.time)+'</time><b>'+safe(t.guest)+'</b><span>'+label(t.route)+'</span><small class="'+tone(t)+'">'+safe(t.status)+'</small></button>').join('');
  renderTrace();
}

function renderTrace() {
  const t = current(), incident = state.incident, recall = t.status === 'Recall';
  const route = state.routes[t.route];
  const from = recall ? t.route : t.status === 'Revised' ? t.history.at(-2).route : null;
  const to = recall ? route.backup : t.route;
  const events = t.history.map(e => {
    const calls = Object.entries(e.sourceReadMs).map(([tool, ms]) => safe(tool)+' · '+safe(ms)+' ms').join('<br>');
    const agent = e.agent === 'box-office' ? 'Box office' : 'Access desk';
    return '<div class="event"><h3>'+agent+' · '+label(e.route)+'</h3><p>'+safe(e.input)+'</p><p>'+safe(e.why)+'</p><small>'+calls+'<br>Turn '+safe(e.message)+'</small></div>';
  }).join('');
  const evidence = incident ? '<div class="event"><h3>House manager · '+label(incident.route)+'</h3><p>'+safe(incident.why)+' '+safe(incident.start)+' to '+safe(incident.end)+'.</p><small>Memory '+safe(incident.memory)+'</small></div>' : '';
  const next = ticketOrder().find(v => v.status === 'Recall' && v.id !== t.id);
  const handoff = t.handoff ? '<details id="handoff"><summary>Shared memory · Two agents</summary>' +
    [t.handoff.scout,t.handoff].map((turn,i) => '<div class="event"><h3>'+safe(turn.model)+' · '+
      (i?'Drafted directions':'Saved the fallback')+'</h3><p>'+safe(turn.answer.note)+'</p><small>'+
      (i?'Read':'Wrote')+' memory '+safe(turn.memory.slice(0,10))+' · '+safe(turn.usage.total)+' tokens' +
      (turn.inference ? ' · '+safe(turn.inference) : '')+'</small></div>').join('') + '</details>' : '';
  $('trace').innerHTML = '<article class="ticket"><div class="line"><h2>'+safe(t.guest)+'</h2><b>'+safe(t.time)+' · '+(t.stepFree?'Step-free':'Stairs')+'</b></div>' +
    '<div class="route">'+(from?'<del class="danger">'+label(from)+'</del> → ':'')+'<span class="'+(from?'good':'')+'">'+label(to)+'</span></div>' +
    '<p>'+safe(t.explanation)+'</p>' +
    (recall?'<button class="primary" id="repair">Revise '+safe(t.guest)+'’s route</button>':next?'<button id="next">Review '+safe(next.guest)+' next</button>':'') +
    '<div class="stub"><h3>Why this route?</h3><p class="hint">“'+safe(t.history.filter(e => e.kind !== 'repair').at(-1).input)+'”</p>' +
    handoff + '<details id="evidence"><summary>Decision trace · '+t.history.length+' '+(t.history.length===1?'turn':'turns')+'</summary>'+evidence+events+
    '<p class="quiet hint">Venue sheet LTN-42 · '+safe(t.source)+'</p></details></div></article>' +
    (incident ? '<form id="late"><label>Guest alias<input name="guest" size="7" maxlength="18" required value="'+(state.tickets.some(v=>v.kind==='late')?'':'Pia')+'"></label>' +
      '<label>Requested route<select name="route">'+options()+'</select></label>' +
      '<label>Arrival<input name="time" type="time" value="19:30" required></label><button>Book</button></form>':'');
  if ($('next')) $('next').onclick = () => choose(next.id);
  if ($('repair')) $('repair').onclick = () => request('/repair', {id:t.id, parent:t.message});
}

function choose(id) {
  if (busy) return;
  selected = id;
  for (const row of document.querySelectorAll('.row')) row.setAttribute('aria-pressed', row.dataset.id===id);
  renderTrace();
  if (matchMedia('(max-width:760px)').matches) $('trace').scrollIntoView({block:'start'});
}

async function request(path, values) {
  if (busy) return;
  busy = true;
  $('error').textContent = $('saved').textContent = '';
  document.querySelectorAll('button').forEach(b => b.disabled = true);
  try {
    const res = await fetch(path, values ? {method:'POST', headers:{'Content-Type':'application/json','X-House':'desk'}, body:JSON.stringify(values)} : {});
    if (!res.ok) throw Error((await res.json()).error);
    if (path === '/audit') {
      const file = document.createElement('a');
      file.href = URL.createObjectURL(await res.blob());
      file.download = res.headers.get('Content-Disposition').split('"')[1];
      file.click();
      setTimeout(() => URL.revokeObjectURL(file.href), 1000);
      $('saved').textContent = 'Verified artifact · '+file.download;
      return;
    }
    state = await res.json();
    if (path === '/late') selected = state.tickets.at(-1).id;
    if (path === '/closure' || path === '/show') selected = ticketOrder()[0].id;
    render();
  } catch (e) {
    $('error').textContent = e.message;
    $('error').scrollIntoView();
  } finally {
    busy = false;
    document.querySelectorAll('button').forEach(b => b.disabled = false);
  }
}
$('list').onclick = e => { const row=e.target.closest('.row'); if (row) choose(row.dataset.id); };
document.addEventListener('submit', e => {
  e.preventDefault();
  const values = Object.fromEntries(new FormData(e.target));
  if (e.target.id === 'late') values.count = state.tickets.length;
  request('/'+e.target.id, values);
});
$('audit').onclick = () => request('/audit', {});
request('/show');
