import { api, dateText, esc, heading, icon, locationText, modeOptions, presets, root, status, submit } from './common.js';
import { atlasMarkup, choicesHtml, receipt, refreshMap } from './demo.js';
import { backendOrigin } from './hosting.js';
import { createStreetMap } from './street-map.js';

const go = path => location.assign(path);
const claims = () => api('/auth/me');

export async function roomsPage() {
  root.innerHTML = `<div class="wrap article">${heading('Your meetings','Open a room or start a new plan.')}
    <div class="actions"><a class="button primary" href="/meetings/new">Create a meeting ${icon('up',15)}</a><a class="button outline" href="/login" id="sign-in">Sign in</a><button type="button" class="button outline" id="sign-out" hidden>Sign out</button></div>
    <p class="status" id="rooms-status" role="status">Loading meetings…</p><div id="room-list"></div>
    <a class="text-link" href="/settings/privacy" id="account-privacy" hidden>Account privacy</a>
    </div>`;
  const region=root.querySelector('#rooms-status');
  try {
    const [list,user,providers]=await Promise.all([api('/rooms'),claims(),api('/providers/status')]);
    root.querySelector('#account-privacy').hidden=!user.signedIn;
    root.querySelector('#sign-in').hidden=user.signedIn || !(providers.google || providers.email);
    if (user.signedIn || user.guest) {
      root.querySelector('#sign-out').hidden=false;
      root.querySelector('#sign-out').addEventListener('click',event=>submit(event.currentTarget,region,async()=>{
        await api('/auth/logout',{}); go('/');
      }));
    }
    status(region,list.length ? '' : 'You don’t have any active rooms. Open an invitation or create a meeting.');
    root.querySelector('#room-list').innerHTML=list.map(r=>`<a class="room-card" href="/meetings/${esc(r.id)}">
      <span><strong>${esc(r.title)}</strong>${r.final ? `<small>${esc(dateText(r.final.when))} · ${esc(r.final.name)}</small>` : ''}</span>
      <span>${r.final ? 'Finalized' : 'Active'} ↗</span></a>`).join('');
  } catch (error) { status(region,error.message,true); }
}

export function createForm() {
  return `<form id="create-room" class="form" method="post">
    <label>Meeting name<input name="title" placeholder="Saturday coffee" required maxlength="100"></label>
    <label>Your display name<input name="name" autocomplete="nickname" required maxlength="60"></label>
    <button class="button primary">Create room ${icon('arrow',16)}</button></form>
    <p class="status" id="create-status" role="status"></p><p class="state-note">Start without an account. Return to your guest meetings from this browser.</p>`;
}

export function wireCreateForm() {
  const form=root.querySelector('#create-room'), region=root.querySelector('#create-status');
  form.addEventListener('submit',event=>{
    event.preventDefault();
    submit(form.querySelector('button'),region,async()=>{
      const room=await api('/rooms',Object.fromEntries(new FormData(form)));
      try { sessionStorage.setItem('meethalf-invite:'+room.id,room.invite); } catch {}
      go('/meetings/'+room.id);
    });
  });
  claims().then(user=>{
    if (user.name && !form.elements.name.value) form.elements.name.value=user.name;
  }).catch(()=>{});
}

export function wireInviteForm() {
  const form=root.querySelector('#invite-open'), region=root.querySelector('#invite-status');
  form.addEventListener('submit',event=>{
    event.preventDefault();
    const entry=new FormData(form).get('invite').trim();
    let url;
    try { url=new URL(entry,location.origin); } catch {}
    if (!url || url.origin!==location.origin || !/^\/join\/[\w-]{43}\/?$/.test(url.pathname)) {
      status(region,'Paste a valid MeetHalf invitation link.',true);
      return;
    }
    go(url.pathname);
  });
}

export function createPage() {
  root.innerHTML=`<div class="wrap article">${heading('Create a meeting','Start a room and invite your group.')}
    <div class="auth-card">${createForm()}</div></div>`;
  wireCreateForm();
}

export function joinPage(token) {
  root.innerHTML=`<div class="wrap article">${heading('Join a meeting','Enter a display name to accept your invitation.')}
    <div class="auth-card"><form id="join-room" class="form" method="post"><label>Your display name<input name="name" required maxlength="60" autocomplete="nickname"></label>
    <button class="button primary">Join meeting ${icon('arrow',16)}</button></form><p class="status" role="status"></p></div></div>`;
  const form=root.querySelector('form'), region=root.querySelector('.status');
  form.addEventListener('submit',event=>{
    event.preventDefault();
    submit(form.querySelector('button'),region,async()=>{
      const room=await api('/rooms/join',{token,name:new FormData(form).get('name')});
      go('/meetings/'+room.id);
    });
  });
}

function passport(room) {
  if (!room.final) return '<p class="state-note">The Meeting Passport is available when the host finalizes a venue and time.</p>';
  const position = room.final.point.map(Number).join(',');
  return `<section class="panel passport"><h2>Meeting Passport</h2><p><strong>${esc(room.final.name)}</strong><br>${esc(dateText(room.final.when))}</p>
    ${room.final.departure ? `<p>Leave by <strong>${esc(dateText(room.final.departure))}</strong> with a five-minute arrival buffer.</p>` : ''}
    <p class="state-note">${esc(room.final.source)}</p>
    <div class="actions"><a class="button primary small" href="/api/v1/rooms/${esc(room.id)}/calendar">Download calendar</a>
    <a class="button outline small" href="https://www.openstreetmap.org/?mlat=${encodeURIComponent(position.split(',')[0])}&amp;mlon=${encodeURIComponent(position.split(',')[1])}" target="_blank" rel="noopener noreferrer">Open venue on map ↗</a>
    <button class="button outline small" type="button" data-action="passport-qr">Itinerary QR</button>
    </div><div data-qr-output></div></section>`;
}

export async function roomPage(id, tab) {
  if (!/^[a-f0-9-]{36}$/.test(id)) {
    root.innerHTML=`<div class="wrap article">${heading('Meeting unavailable','Open the invitation link to join a meeting.')}</div>`;
    return;
  }
  const path='/rooms/'+id;
  let room, chosen, clearMap, street, invitation='', active=false;
  try { invitation=sessionStorage.getItem('meethalf-invite:'+id)||''; } catch {}
  root.innerHTML=`<div class="wrap workbench">
    <div class="page-heading"><a class="text-link" href="/meetings">${icon('left',15)} My meetings</a><h1 id="room-title">Opening meeting…</h1></div>
    <div class="strip"><span class="room-status micro" id="connection">Connecting</span><span class="state-note" id="room-context"></span></div>
    <p class="status" id="room-status" role="status"></p>
    <div class="work-grid"><div>
      <div class="strip"><button type="button" class="button outline small" data-action="street">Show street map</button>
        <span class="state-note">Street data © OpenStreetMap contributors</span></div>
      ${atlasMarkup('Private room')}
      <div id="street-panel" hidden>
        <div class="street-map" id="street-map" aria-label="Interactive street map"></div>
        <div class="actions below" id="street-picks">
          <button type="button" class="button outline small" data-action="pin-origin">Place my origin</button>
          <button type="button" class="button outline small" data-action="pin-venue" hidden>Place a venue</button>
        </div><p class="status" role="status" id="street-status"></p>
      </div>
      <div class="below" id="passport"></div><div class="below" id="room-host"></div></div>
    <div class="panel">
      <h2>Participants</h2><ul id="room-people" class="people"></ul>
      <details class="room-settings" open id="origin-section" hidden><summary>Your private starting point</summary>
      <form class="form" id="start-form" method="post"><div class="controls">
      <label>Latitude<input name="lat" type="number" step="any" min="-90" max="90" required></label>
      <label>Longitude<input name="lon" type="number" step="any" min="-180" max="180" required></label>
      <label>Transport<select name="mode" aria-label="Transport">${modeOptions()}</select></label>
      <label>Maximum minutes<input name="limit" type="number" min="1" max="360" placeholder="Any"></label></div>
      <div class="actions"><button type="button" class="button outline small" data-action="position">${icon('pinpoint',15)} Use my location</button>
      <button type="button" class="button outline small" data-action="clear">Clear origin</button></div>
      <label class="check"><input name="consent" type="checkbox" required> Use my origin for this meeting’s travel estimates.</label>
      <button class="button primary">Save origin and mark ready</button></form>
      <form class="form" id="geocode-form" method="post" hidden><label>Find an address<input name="address" maxlength="180" required minlength="3"></label><button class="button outline small">Search address</button><div id="geocode-options"></div></form>
      </details><p class="state-note" id="origin-retention" hidden>Starting points were cleared when the room closed for changes.</p>
      <details class="room-settings" id="schedule-panel" hidden><summary>Find a time that works</summary>
        <form class="form" id="availability-form" method="post">
          <label>Available from<input name="availableFrom" type="datetime-local" required></label>
          <label>Available until<input name="availableUntil" type="datetime-local" required></label>
          <div class="actions"><button class="button outline small">Save availability</button>
            <button type="button" class="button outline small" data-action="clear-availability">Clear availability</button></div>
        </form><div id="availability-summary" aria-live="polite"></div>
      </details>
      <div id="room-results"></div></div></div></div>`;
  const region=root.querySelector('#room-status'), connection=root.querySelector('#connection');
  const origin=root.querySelector('#start-form'), host=root.querySelector('#room-host');
  const results=root.querySelector('#room-results'), address=root.querySelector('#geocode-form');
  address.style.display='none';
  const availability=root.querySelector('#availability-form');
  let dirty=false, availabilityDirty=false, geocodes=[];
  const own = () => room.participants.find(p=>p.id===room.self);
  const locked = () => room.closed || room.final;
  const inviteLink = () => location.origin + '/join/' + invitation;
  const dateValue = (value=Date.now()+86400000) => {
    const date=new Date(value);
    date.setMinutes(date.getMinutes()-date.getTimezoneOffset());
    return date.toISOString().slice(0,16);
  };

  function renderAvailability() {
    const schedule=room.availability;
    root.querySelector('#schedule-panel').hidden=!schedule || Boolean(locked());
    if (!schedule || locked()) return;
    if (!availabilityDirty) {
      availability.elements.availableFrom.value=schedule.self ? dateValue(schedule.self[0]) : '';
      availability.elements.availableUntil.value=schedule.self ? dateValue(schedule.self[1]) : '';
    }
    const common=schedule.common[0];
    root.querySelector('#availability-summary').innerHTML=`<p class="state-note">${schedule.responses} of ${room.participants.length} participants shared an upcoming window.</p>
      ${common ? `<p class="state-note">Overlap from ${esc(dateText(common[0]))} to ${esc(dateText(common[1]))}.</p>
        ${room.isHost && room.results?.candidates?.length ? '<button type="button" class="button small outline" data-action="use-overlap">Use the shared time</button>' : ''}`
        : schedule.responses>1 ? '<p class="state-note">The submitted windows do not overlap yet.</p>' : ''}`;
  }

  function syncOrigin(force = false) {
    if (dirty && !force) return;
    const person=own();
    origin.elements.lat.value=person.point?.[0] ?? '';
    origin.elements.lon.value=person.point?.[1] ?? '';
    origin.elements.mode.value=person.mode;
    origin.elements.limit.value=person.limit ?? '';
    origin.elements.consent.checked=person.hasOrigin && Boolean(person.point);
    dirty=false;
  }

  function renderHost() {
    if (!room.isHost || locked()) { host.innerHTML=''; return; }
    const selection=host.querySelector('[name=preset]')?.value || room.results?.preset || 'balanced';
    const meetingTime=host.querySelector('[name=when]')?.value || dateValue();
    const finalVenue=host.querySelector('#final-form [name=candidate]')?.value || '';
    const venueOpen=host.querySelector('details')?.open;
    const existingVenue = Object.fromEntries(new FormData(host.querySelector('#venue-form') || document.createElement('form')));
    host.innerHTML=`<section class="panel"><h2>Host controls</h2>
      <div class="actions"><button type="button" class="button outline small" data-action="invite">${invitation?'Replace invitation':'Create invitation'}</button>
      ${invitation ? '<button type="button" class="button outline small" data-action="copy">Copy invitation</button><button type="button" class="button outline small" data-action="invite-qr">Invitation QR</button>' : ''}
      <button type="button" class="button outline small" data-action="close">Close room</button></div>
      ${invitation?`<p class="invite"><a href="${esc(inviteLink())}">${esc(inviteLink())}</a></p><div data-qr-output></div>`:''}
      <details class="room-settings" ${venueOpen ? 'open' : ''}><summary>Add a venue by coordinates</summary>
      <form class="form" id="venue-form" method="post"><label>Venue name<input name="name" required maxlength="80" value="${esc(existingVenue.name)}"></label>
      <div class="controls"><label>Latitude<input name="lat" type="number" required step="any" min="-90" max="90" value="${esc(existingVenue.lat)}"></label>
      <label>Longitude<input name="lon" type="number" required step="any" min="-180" max="180" value="${esc(existingVenue.lon)}"></label></div>
      <button class="button outline small">Add venue</button></form>
      <p class="state-note">${room.manual.length ? room.manual.map(v=>esc(v.name)).join(' · ') : 'Add alternatives by coordinates or use the configured venue provider.'}</p></details>
      <form class="form" id="rank-form" method="post"><label>Optimization<select name="preset">${presets}</select></label>
      <button class="button primary">Compare venues ${icon('arrow',15)}</button></form>
      ${room.results?.candidates?.length ? `<form class="form" id="final-form" method="post">
      <label>Meeting time<input type="datetime-local" name="when" value="${esc(meetingTime)}" required></label>
      <label>Final venue<select name="candidate"><option value="">Most votes · ranking breaks ties</option>
      ${room.results.candidates.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select></label><button class="button outline">Finalize meeting</button></form>`:''}
      </section>`;
    host.querySelector('[name=preset]').value=selection;
    const finalSelect=host.querySelector('#final-form [name=candidate]');
    if (finalSelect && [...finalSelect.options].some(option=>option.value===finalVenue)) finalSelect.value=finalVenue;
  }

  function renderResults() {
    const candidates=room.results?.candidates || [];
    const totals={};
    for (const value of Object.values(room.votes)) totals[value]=(totals[value]||0)+1;
    if (!candidates.some(c=>c.id===chosen)) chosen=candidates[0]?.id;
    const candidate=candidates.find(c=>c.id===chosen);
    results.innerHTML=room.results ? `<h3 class="below">Recommended venues</h3><p class="state-note">${esc(room.results.source)}</p>
      <div class="results">${choicesHtml(candidates,chosen,totals)}</div>
      ${candidate && !locked() ? `<button type="button" class="button primary small below" data-action="vote">${room.votes[room.self]===chosen ? 'Your vote is here' : 'Vote for this venue'}</button>` : ''}
      ${receipt(candidate,room.participants,candidates.filter(c=>c.id!==chosen),false)}
      ${Object.keys(room.results.rejected).length ? `<p class="state-note">Excluded venues · ${Object.values(room.results.rejected).map(esc).join(' · ')}</p>`:''}` :
      '<p class="state-note below">Recommendations appear after the host compares venues.</p>';
    clearMap?.();
    if (street && !root.querySelector('#street-panel').hidden) {
      street.update({origin:own(),venues:[...candidates,...room.manual],chosen,final:room.final});
    } else {
      clearMap=refreshMap(root.querySelector('.atlas'),{city:'Private room',source:room.results?.source || 'Your origin and candidate locations',
        participants:room.participants,candidates:[...candidates,...room.manual]},candidate || room.final || room.manual[0]);
    }
  }

  function render(incoming) {
    if (room && incoming.version <= room.version) return;
    room=incoming;
    document.title=room.title+' · MeetHalf';
    root.querySelector('#room-title').textContent=room.title;
    root.querySelector('#room-context').textContent=(room.closed?'Closed':room.final?'Finalized':'Open')+' · expires '+dateText(room.expires*1000);
    root.querySelector('#room-people').innerHTML=room.participants.map(p=>`<li><i class="legend-dot" style="--route:${esc(p.color)}"></i><span><b>${esc(p.name)}${p.id===room.self?' (you)':''}</b>
      <small>${locked()?'Origin cleared':p.hasOrigin?'Origin saved':'Waiting for origin'}</small></span>
      <span>${room.final?'Plan set':room.closed?'Closed':p.ready?'Ready':'Waiting'}</span></li>`).join('');
    root.querySelector('#origin-section').hidden=Boolean(locked());
    root.querySelector('#origin-retention').hidden=!locked();
    root.querySelector('#street-picks').hidden=Boolean(locked());
    root.querySelector('[data-action=pin-venue]').hidden=!room.isHost;
    for (const input of origin.elements) input.disabled=Boolean(locked());
    syncOrigin();
    renderHost();
    renderResults();
    renderAvailability();
    root.querySelector('#passport').innerHTML=room.final ? passport(room) : '';
    if (tab==='itinerary' && room.final) root.querySelector('#passport').scrollIntoView({block:'nearest'});
  }
  async function fetchRoom() {
    try { render(await api(path)); }
    catch (error) { status(region,error.message,true); connection.textContent='Unavailable'; }
  }
  try { render(await api(path)); active=true; }
  catch (error) {
    root.innerHTML=`<div class="wrap article">${heading('Meeting unavailable',esc(error.message))}<a class="button outline" href="/meetings">My meetings</a></div>`;
    return;
  }

  api('/providers/status').then(info=>{
    if (info.geocoding && !locked()) { address.hidden=false; address.style.display=''; }
  }).catch(()=>{});
  const invalidate=event=>{
    try { if (JSON.parse(event.data).version > room.version) fetchRoom(); } catch {}
  };
  let socket, stream, heartbeat, polling, reconnect, reconnectDelay=1000;
  function retrySocket() {
    if (!active || reconnect) return;
    reconnect=setTimeout(()=>{
      reconnect=null;
      connectSocket();
    },reconnectDelay);
    reconnectDelay=Math.min(reconnectDelay*2,30000);
  }
  function usePolling() {
    if (!active || polling) return;
    connection.textContent='Live · periodic refresh';
    polling=setInterval(fetchRoom,5000);
  }
  function useStream() {
    if (!active || stream) return;
    stream=new EventSource('/api/v1'+path+'/events');
    stream.onopen=()=>{connection.textContent='Live · event stream';};
    stream.onmessage=invalidate;
    stream.onerror=()=>{stream.close();usePolling();};
    stream.addEventListener('unavailable',()=>{stream.close();fetchRoom();});
    fetchRoom();
  }
  async function connectSocket() {
    try {
      const destination = new URL(backendOrigin || location.origin);
      destination.protocol=destination.protocol==='https:'?'wss:':'ws:';
      const address=destination.origin+'/ws/v1'+path;
      const ticket = backendOrigin ? (await api(path+'/socket-ticket',{})).ticket : null;
      if (!active) return;
      socket=ticket ? new WebSocket(address,['meethalf-room',ticket]) : new WebSocket(address);
      socket.onopen=()=>{
        reconnectDelay=1000;
        clearInterval(polling);
        polling=null;
        stream?.close();
        stream=null;
        connection.textContent='Live · WebSocket';
        heartbeat=setInterval(()=>{if(socket.readyState===1)socket.send('ping');},15000);
      };
      socket.onmessage=invalidate;
      socket.onclose=()=>{clearInterval(heartbeat);useStream();retrySocket();};
      socket.onerror=useStream;
    } catch { useStream(); retrySocket(); }
  }
  connectSocket();
  const themeWatcher=new MutationObserver(()=>street?.syncTheme());
  themeWatcher.observe(document.documentElement,{attributeFilter:['data-theme']});
  addEventListener('pagehide',()=>{active=false;clearInterval(heartbeat);clearInterval(polling);clearTimeout(reconnect);socket?.close();stream?.close();street?.close();themeWatcher.disconnect();},{once:true});

  origin.addEventListener('input',()=>{dirty=true;});
  availability.addEventListener('input',()=>{availabilityDirty=true;});
  availability.addEventListener('submit',event=>{
    event.preventDefault();
    const data=new FormData(availability);
    submit(availability.querySelector('button'),region,async()=>{
      const incoming=await api(path+'/availability/me',{
        start:new Date(data.get('availableFrom')).toISOString(),
        end:new Date(data.get('availableUntil')).toISOString()
      },'PATCH');
      availabilityDirty=false;
      render(incoming);
      status(region,'Availability saved.');
    });
  });
  origin.addEventListener('submit',event=>{
    event.preventDefault();
    const data=new FormData(origin);
    submit(origin.querySelector('button[type=submit], button:not([type])'),region,async()=>{
      render(await api(path+'/participants/me',{point:[Number(data.get('lat')),Number(data.get('lon'))],
        mode:data.get('mode'),limit:Number(data.get('limit'))||null,consent:data.has('consent'),ready:true},'PATCH'));
      syncOrigin(true);
      status(region,'Your private origin is saved.');
    });
  });
  address.addEventListener('submit',event=>{
    event.preventDefault();
    submit(address.querySelector('button'),region,async()=>{
      geocodes=await api('/geocoding/search',{query:new FormData(address).get('address')});
      address.querySelector('#geocode-options').innerHTML=geocodes.length ? geocodes.map((g,i)=>
        `<button type="button" class="button outline small" data-address="${i}">${esc(g.name)}</button>`).join(' ') : 'No matching addresses.';
    });
  });
  host.addEventListener('submit',event=>{
    event.preventDefault();
    const form=event.target, data=new FormData(form), button=form.querySelector('button');
    submit(button,region,async()=>{
      if (form.id==='rank-form') render(await api(path+'/recommendations',{preset:data.get('preset')}));
      if (form.id==='venue-form') {
        const incoming=await api(path+'/venues',{name:data.get('name'),point:[Number(data.get('lat')),Number(data.get('lon'))]});
        form.reset(); render(incoming); status(region,'Venue added.');
      }
      if (form.id==='final-form') render(await api(path+'/finalize',{candidate:data.get('candidate')||null,when:new Date(data.get('when')).toISOString()}));
    });
  });
  root.addEventListener('click',event=>{
    const option=event.target.closest('[data-candidate]');
    if (option) {chosen=option.dataset.candidate;renderResults();[...results.querySelectorAll('[data-candidate]')].find(el=>el.dataset.candidate===chosen)?.focus();return;}
    const addressButton=event.target.closest('[data-address]');
    if (addressButton) {
      const point=geocodes[+addressButton.dataset.address].point;
      [origin.elements.lat.value,origin.elements.lon.value]=point; dirty=true; return;
    }
    const button=event.target.closest('[data-action]');
    if (!button) return;
    const action=button.dataset.action;
    if (action==='clear-availability') {
      submit(button,region,async()=>{
        const incoming=await api(path+'/availability/me',{},'PATCH');
        availabilityDirty=false;
        render(incoming);
        status(region,'Availability cleared.');
      });
      return;
    }
    if (action==='use-overlap') {
      const input=host.querySelector('#final-form [name=when]');
      if (input && room.availability.common[0]) {
        const rounded=Math.ceil(Date.parse(room.availability.common[0][0])/60000)*60000;
        if (rounded<Date.parse(room.availability.common[0][1])) {
          input.value=dateValue(rounded);
          input.focus();
        } else status(region,'That overlap is shorter than a minute. Choose a time manually.',true);
      }
      return;
    }
    if (action==='pin-origin' || action==='pin-venue') {
      street?.pick(action==='pin-origin'?'origin':'venue');
      return;
    }
    if (action==='street') {
      submit(button,region,async()=>{
        const panel=root.querySelector('#street-panel'), atlas=root.querySelector('.atlas');
        panel.hidden=!panel.hidden;
        atlas.hidden=!panel.hidden;
        button.textContent=panel.hidden?'Show street map':'Show atlas summary';
        if (panel.hidden) {renderResults();return;}
        try {
          if (!street) {
            const streetStatus=root.querySelector('#street-status');
            street=await createStreetMap(root.querySelector('#street-map'), message=>status(streetStatus,message), {
              initial:own().point || room.final?.point || room.manual[0]?.point,
              picked:(target,point)=>{
                if (locked()) return;
                const form=target==='origin'?origin:host.querySelector('#venue-form');
                if (!form) return;
                if (target==='venue') form.closest('details').open=true;
                [form.elements.lat.value,form.elements.lon.value]=point;
                if (target==='origin') dirty=true;
                status(streetStatus,target==='origin'?'Pin placed. Review and save your origin.':'Pin placed. Enter a venue name and save it.');
              }
            });
          }
          street.resize();
          renderResults();
        } catch (error) {
          panel.hidden=true; atlas.hidden=false; button.textContent='Show street map';
          throw new Error('The street map could not load. The atlas summary and manual coordinates are still available.');
        }
      });
      return;
    }
    if (action==='position') {
      if (!navigator.geolocation) {status(region,'Location is unavailable in this browser.',true);return;}
      status(region,'Waiting for browser location permission…');
      navigator.geolocation.getCurrentPosition(({coords})=>{
        origin.elements.lat.value=coords.latitude.toFixed(6);origin.elements.lon.value=coords.longitude.toFixed(6);
        street?.center([coords.latitude,coords.longitude]);
        dirty=true;status(region,'Location found, accurate to about '+Math.round(coords.accuracy)+' m. Review it before saving.');
      },error=>status(region,error.code===1?'Location permission denied. Enter coordinates instead.':'Could not determine your location. Enter coordinates instead.',true),
      {maximumAge:0,timeout:10000});
      return;
    }
    submit(button,region,async()=>{
      if (action==='clear') {
        render(await api(path+'/participants/me',{point:null,mode:own().mode},'PATCH'));syncOrigin(true);status(region,'Your origin was removed.');
      }
      if (action==='invite') {
        invitation=(await api(path+'/invite',{})).invite;
        try {sessionStorage.setItem('meethalf-invite:'+room.id,invitation);} catch {}
        renderHost();status(region,'Invitation is ready.');
      }
      if (action==='copy') {
        await navigator.clipboard.writeText(inviteLink());status(region,'Invitation copied.');
      }
      if (action==='invite-qr' || action==='passport-qr') {
        const isInvite=action==='invite-qr';
        const qr=await api(path+'/qr',isInvite ? {token:invitation} : {});
        const image=document.createElement('img');
        image.className='qr-code';
        image.alt=isInvite?'Meeting invitation QR code':'Meeting itinerary QR code';
        image.src=qr.image;
        (isInvite?host:root.querySelector('#passport')).querySelector('[data-qr-output]').replaceChildren(image);
      }
      if (action==='vote') {render(await api(path+'/votes',{candidate:chosen}));status(region,'Vote saved.');}
      if (action==='close' && confirm('Close this meeting and clear all starting points?')) render(await api(path+'/close',{}));
    });
  });
}
