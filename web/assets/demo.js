import { api, dateText, esc, heading, icon, modeOptions, presets, root, status, time } from './common.js';
import { drawAtlas } from './atlas.js';

export function atlasMarkup(city, hero = false, editable = false) {
  return `<div class="atlas ${hero ? 'hero-atlas' : 'workspace-atlas'} ${editable ? 'editable' : ''}">
    <div class="atlas-head micro"><span>⌖ &nbsp; The Meeting Atlas</span><span data-city>${esc(city)}</span></div>
    <canvas aria-label="Meeting map. Travel times and venue details are available in the results list." role="img"></canvas>
    <div class="atlas-loading" data-atlas-status>Calculating routes…</div>
    <div class="atlas-footer"><div><div class="atlas-legend" data-legend></div><div class="atlas-caption" data-source>Simulated road network</div></div>
    <button type="button" aria-label="Replay route convergence" title="Replay route convergence" data-replay>${icon('play',15)}</button></div>
  </div>`;
}

export function refreshMap(container, data, candidate, options = {}) {
  container.querySelector('[data-city]').textContent = data.city;
  container.querySelector('[data-atlas-status]').hidden = true;
  container.querySelector('[data-atlas-status]').style.display = 'none';
  container.querySelector('[data-source]').textContent = data.source;
  container.querySelector('[data-replay]').hidden = !candidate?.routes?.some(route => route.length > 1);
  container.querySelector('[data-legend]').innerHTML = data.participants.map(p =>
    `<span><i class="legend-dot" style="--route:${esc(p.color)}"></i>${esc(p.name)}</span>`).join('');
  return drawAtlas(container, data, candidate, options);
}

export function receipt(candidate, participants, alternatives = [], opened = true) {
  if (!candidate) return '';
  return `<details class="receipt" ${opened ? 'open' : ''}><summary>Fairness receipt · ${esc(candidate.name)}</summary>
  <div class="metrics">
    <div><b>${time(candidate.maximum)}</b><small>Longest trip</small></div>
    <div><b>${time(candidate.total)}</b><small>Total travel</small></div>
    <div><b>${time(candidate.spread)}</b><small>Travel-time gap</small></div>
  </div>
  ${candidate.trips.map((trip,i) => `<div class="mini-row">
    <span>${esc(participants[i]?.name || 'Participant')}</span><div class="bar-track" aria-hidden="true"><i style="--bar:${candidate.maximum ? trip/candidate.maximum*100 : 0}%;--route:${esc(participants[i]?.color)}"></i></div><strong>${time(trip)}</strong>
  </div>`).join('')}
  <p class="state-note">Normalized penalties · longest ${candidate.breakdown.maximum.toFixed(2)} · total ${candidate.breakdown.total.toFixed(2)} · gap ${candidate.breakdown.spread.toFixed(2)}. Lower is better.</p>
  ${alternatives.length ? `<p class="state-note">Compared with ${esc(alternatives[0].name)}, the longest trip changes by ${(candidate.maximum-alternatives[0].maximum).toFixed(1)} min and total travel changes by ${(candidate.total-alternatives[0].total).toFixed(1)} min.</p>` : ''}
  </details>`;
}

export function choicesHtml(candidates, selected, votes = {}, startIndex = 0) {
  return candidates.map((c,i) => `<button type="button" class="recommendation" data-candidate="${esc(c.id)}" aria-pressed="${c.id===selected}">
    <span><b>${esc(c.name)}</b><small>${i+startIndex===0 ? 'Top match · ' : ''}${esc(c.category)}${c.pareto ? ' · Pareto' : ''}${votes[c.id] ? ' · '+votes[c.id]+' vote(s)' : ''}</small></span>
    <span class="metric">${time(c.maximum)}</span></button>`).join('');
}

function labDetails(data) {
  const named = key => data.candidates.find(c => c.id === key)?.name || 'No feasible venue';
  return `<details class="panel lab-block" open><summary>Algorithm comparison</summary>
    <div class="grid-scroll"><table class="matrix"><thead><tr><th>Strategy</th><th>Best available venue</th></tr></thead><tbody>
    ${Object.entries(data.baselines).map(([label,id]) => `<tr><th>${esc(label)}</th><td>${esc(named(id))}</td></tr>`).join('')}
    <tr><th>Minimax</th><td>${esc([...data.candidates].sort((a,b)=>a.maximum-b.maximum||a.total-b.total||a.id.localeCompare(b.id))[0]?.name || 'No feasible venue')}</td></tr>
    <tr><th>Minimum total travel</th><td>${esc([...data.candidates].sort((a,b)=>a.total-b.total||a.maximum-b.maximum||a.id.localeCompare(b.id))[0]?.name || 'No feasible venue')}</td></tr>
    <tr><th>Current FairMeet ranking</th><td>${esc(data.candidates[0]?.name || 'No feasible venue')}</td></tr>
    </tbody></table></div></details>
    <details class="panel lab-block"><summary>MeetHalf Replay · inspect routing and filtering</summary>
    <p class="state-note">Start with ${data.participants.length} origins on ${Object.keys(data.network.nodes).length} graph nodes. Compute journeys to ${data.venues.length} candidates, reject infeasible journeys, then rank ${data.candidates.length} venues.</p>
    <div class="grid-scroll"><table class="matrix"><thead><tr><th>Participant</th>${data.venues.map(v=>`<th>${esc(v.name)}</th>`).join('')}</tr></thead>
    <tbody>${data.matrix.map((row,i)=>`<tr><th>${esc(data.participants[i].name)}</th>${row.map(t=>`<td>${t===null ? 'Unreachable' : time(t)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <ul>${Object.entries(data.rejected).map(([key,reason])=>`<li>${esc(data.venues.find(v=>v.id===key)?.name)} · ${esc(reason)}</li>`).join('')}</ul></details>`;
}

export async function demoPage(lab = false) {
  document.title = (lab ? 'Algorithm Lab' : 'Live demo') + ' · MeetHalf';
  root.innerHTML = `<div class="wrap workbench">${heading(lab ? 'Algorithm Lab' : 'The Meeting Atlas',lab ?
    'Compare geographic baselines, shortest-path travel times, and multi-objective rankings.' :
    'Try a group meeting with simulated travel data. Drag a participant marker to move their starting point.')}
    <div class="strip">
      <label class="field">Scenario<select id="scenario"><option value="jaipur">Jaipur · four friends</option><option value="bengaluru">Bengaluru · five coworkers</option><option value="delhi">Delhi NCR · three travelers</option></select></label>
      <a class="text-link" href="${lab ? '/demo' : '/lab'}">${lab ? 'Live demo' : 'Algorithm Lab'} ${icon('up',14)}</a>
    </div>
    <div class="work-grid"><div id="map-area">${atlasMarkup('Jaipur',false,true)}<div id="lab-details"></div></div>
    <div class="panel" aria-label="Comparison controls"><h2>Participants</h2><ul class="people" id="demo-people"></ul>
      <form id="options" class="form"><div class="controls"><label>Optimization<select name="preset">${presets}</select></label>
      <label>Maximum minutes<input type="number" name="limit" min="1" max="360" placeholder="Any"></label></div>
      <details class="room-settings"><summary>Filters and custom weights</summary><div class="controls">
      <label>Category<select name="category"><option value="">Any</option><option>Café</option><option>Park</option><option>Library</option><option>Restaurant</option></select></label>
      <label class="check"><input type="checkbox" name="wheelchair"> Verified step-free venue</label>
      <label>Longest trip<input type="number" min="0" max="100" name="maxWeight" placeholder="Preset"></label>
      <label>Total travel<input type="number" min="0" max="100" name="totalWeight" placeholder="Preset"></label>
      <label>Travel-time gap<input type="number" min="0" max="100" name="spreadWeight" placeholder="Preset"></label></div></details>
      <button class="button primary" type="submit">Compare venues ${icon('arrow',16)}</button></form>
      <p class="status" id="demo-status" role="status"></p><div id="demo-results"></div><div id="demo-passport"></div>
    </div></div></div>`;
  const scenario = root.querySelector('#scenario');
  const panel = root.querySelector('#demo-people');
  const form = root.querySelector('#options');
  const region = root.querySelector('#demo-status');
  const results = root.querySelector('#demo-results');
  const passport = root.querySelector('#demo-passport');
  const details = root.querySelector('#lab-details');
  let data, selection, modes, nodes, clearMap, generation = 0, timer;

  function setResultsPending(pending) {
    results.setAttribute('aria-busy',String(pending));
    for (const button of results.querySelectorAll('button')) button.disabled=pending;
  }

  function schedule() {
    clearTimeout(timer);
    ++generation;
    setResultsPending(true);
    timer = setTimeout(run, 240);
  }

  function renderParticipants() {
    panel.innerHTML = data.participants.map((p,i) => `<li><i class="legend-dot" style="--route:${p.color}"></i><span>
      <b>${esc(p.name)}</b><small>${esc(p.label)}${nodes && nodes[i]!==undefined ? ' · pin editable' : ''}</small></span>
      <select aria-label="${esc(p.name)} transportation" data-mode="${i}">${modeOptions(p.mode)}</select></li>`).join('');
  }

  function renderChoices() {
    const candidate = data.candidates.find(c => c.id === selection);
    clearMap?.();
    clearMap = refreshMap(root.querySelector('.atlas'),data,candidate,{drag:(index,node) => {
      nodes = [...(nodes || data.participants.map(p => p.node))];
      nodes[index] = node;
      run();
    }});
    results.innerHTML = data.candidates.length ? `<h3 class="below">Recommended venues</h3><div class="results">${choicesHtml(data.candidates,selection)}</div>
      ${receipt(candidate,data.participants,data.candidates.filter(c=>c.id!==selection))}
      <button class="button outline small" type="button" data-simulate>Simulate a group vote</button>` :
      '<p class="state-note below">None of the fixture venues meet these constraints. Inspect rejected venues in MeetHalf Replay.</p>';
    details.innerHTML = labDetails(data);
    passport.innerHTML = '';
  }

  async function run() {
    clearTimeout(timer);
    const current = ++generation;
    setResultsPending(true);
    const values = new FormData(form);
    const weights = ['maxWeight','totalWeight','spreadWeight'].map(k => values.get(k));
    status(region,'Calculating the travel matrix…');
    try {
      const answer = await api('/demo',{scenario:scenario.value,preset:values.get('preset'),modes,nodes,
        limit:Number(values.get('limit'))||null,category:values.get('category')||null,wheelchair:values.has('wheelchair'),
        weights:weights.some(w=>w!=='') ? weights.map(Number) : null});
      if (current !== generation) return;
      data = answer;
      selection = data.candidates[0]?.id;
      renderParticipants();
      renderChoices();
      status(region,`${data.candidates.length} feasible venues · ${Object.keys(data.rejected).length} excluded`);
    } catch (error) {
      if (current === generation) status(region,error.message,true);
    } finally {
      if (current === generation) setResultsPending(false);
    }
  }
  scenario.addEventListener('change',() => { modes=undefined; nodes=undefined; run(); });
  panel.addEventListener('change', event => {
    if (!event.target.matches('[data-mode]')) return;
    modes=[...(modes || data.participants.map(p=>p.mode))];
    modes[+event.target.dataset.mode]=event.target.value;
    schedule();
  });
  form.addEventListener('submit', event => { event.preventDefault(); clearTimeout(timer); run(); });
  results.addEventListener('click', event => {
    const option=event.target.closest('[data-candidate]');
    if (option) {
      selection=option.dataset.candidate;
      renderChoices();
      [...results.querySelectorAll('[data-candidate]')].find(el=>el.dataset.candidate===selection)?.focus();
    }
    if (event.target.closest('[data-simulate]')) {
      const candidate=data.candidates.find(c=>c.id===selection);
      const votes=data.participants.map((_,i)=>i%3===1 && data.candidates.length>1 ? data.candidates.find(c=>c.id!==selection).id : selection);
      const meeting = new Date();
      meeting.setDate(meeting.getDate()+1);
      meeting.setHours(16,0,0,0);
      passport.innerHTML=`<section class="panel passport below"><h3>Meeting Passport</h3><p><strong>${esc(candidate.name)}</strong><br>${esc(dateText(meeting))}</p>
        <p class="state-note">Simulated vote · ${votes.filter(v=>v===selection).length} of ${votes.length} voted for this venue</p>
        ${candidate.trips.map((trip,i)=>`<p class="state-note">${esc(data.participants[i].name)} leaves at ${new Date(meeting.getTime()-(trip+5)*60000).toLocaleTimeString([], {hour:'numeric',minute:'2-digit'})}</p>`).join('')}
        </section>`;
      passport.scrollIntoView({block:'nearest'});
    }
  });
  await run();
}
