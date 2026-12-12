import { api, dateText, esc, heading, icon, locationText, modeOptions, preferDateLocale, presets, root, status, submit } from './common.js';
import { choicesHtml, receipt } from './demo.js';
import { backendOrigin } from './hosting.js';
import { createStreetMap } from './street-map.js';
import { createGoogleMap } from './google-map.js';
import {t} from './i18n.js';

const go = path => location.assign(path);
const claims = () => api('/auth/me');
const categories = '<option value="">Cafés and restaurants</option>'+['Café','Restaurant','Library','Arts centre','Market','Park','Shopping mall','Coworking space','Entertainment','Landmark','Custom point']
  .map(category=>`<option>${category}</option>`).join('');
const validPoint = ([lat,lon]) => lat!=='' && lon!=='' && Math.abs(Number(lat))<=90 && Math.abs(Number(lon))<=180;
const dateValue = (value=Date.now()+86400000) => {
  const date=new Date(value);
  date.setMinutes(date.getMinutes()-date.getTimezoneOffset());
  return date.toISOString().slice(0,16);
};
const fairnessMetrics = [['maximum','Longest trip'],['total','Total travel'],['spread','Travel-time gap']];

function relativeEffort(venue, candidates, key) {
  const values=candidates.map(candidate=>candidate[key]);
  const min=Math.min(...values), max=Math.max(...values);
  return max>min ? (venue[key]-min)/(max-min) : 0;
}

function drawRadar(canvas, venue, candidates) {
  const context=canvas.getContext('2d');
  if (!context) return;
  const color=getComputedStyle(canvas);
  const point=(index,radius)=>[160+Math.sin(index*2*Math.PI/3)*radius,96-Math.cos(index*2*Math.PI/3)*radius];
  const draw=(points, fill=false)=>{
    context.beginPath();
    points.forEach(([x,y],index)=>index ? context.lineTo(x,y) : context.moveTo(x,y));
    context.closePath();
    if (fill) context.fill();
    context.stroke();
  };
  context.strokeStyle=color.getPropertyValue('--line-strong').trim();
  for (const radius of [18,36,54]) draw(fairnessMetrics.map((_,index)=>point(index,radius)));
  context.fillStyle=color.getPropertyValue('--text').trim();
  context.font='12px sans-serif';
  context.textAlign='center';
  fairnessMetrics.forEach(([,label],index)=>{
    const [x,y]=point(index,index ? 88 : 68);
    context.fillText(label,x,y+4);
  });
  context.fillStyle='#7ca74650';
  context.strokeStyle='#6e9c3a';
  context.lineWidth=3;
  draw(fairnessMetrics.map(([key],index)=>point(index,7+47*relativeEffort(venue,candidates,key))),true);
}

export async function roomsPage() {
  root.innerHTML = `<div class="wrap article">${heading('Your meetings','Open a room or start a new plan.')}
    <div class="actions"><a class="button primary" href="/meetings/new">${t('Create a meeting')} ${icon('up',15)}</a><a class="button outline" href="/login" id="sign-in">${t('Sign in')}</a><button type="button" class="button outline" id="sign-out" hidden>${t('Sign out')}</button></div>
    <p class="status" id="rooms-status" role="status">${t('Loading meetings…')}</p><div id="room-list"></div><div id="preferences"></div>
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
    const drawMeetings=()=>{
      const groups=[
        ['Upcoming meetings',list.filter(r=>r.final?.nextWhen && !r.closed).sort((a,b)=>Date.parse(a.final.nextWhen)-Date.parse(b.final.nextWhen))],
        ['Active rooms',list.filter(r=>!r.closed && !r.final)],
        ['Recent meetings',list.filter(r=>r.closed || (r.final && !r.final.nextWhen))]
      ];
      root.querySelector('#room-list').innerHTML=groups.filter(([,items])=>items.length).map(([title,items])=>`<h2>${t(title)}</h2>
        ${items.map(r=>`<a class="room-card" href="/meetings/${esc(r.id)}">
        <span><strong>${esc(r.title)}</strong>${r.final ? `<small>${esc(dateText(r.final.nextWhen || r.final.when))} · ${esc(r.final.name)}</small>` : ''}</span>
        <span>${t(r.final?.cancelled ? 'Cancelled' : r.closed ? 'Closed' : r.final ? 'Finalized' : 'Resume')} ↗</span></a>`).join('')}`).join('');
    };
    drawMeetings();
    if (user.signedIn || user.guest) {
      const settings=await api('/preferences');
      preferDateLocale(settings.locale);
      drawMeetings();
      const panel=root.querySelector('#preferences');
      panel.innerHTML=`<details class="panel room-settings"><summary>${t('Profile and saved places')}</summary>
        <form class="form"><label>${t('Default display name')}<input name="name" maxlength="60" value="${esc(settings.name || user.name)}"></label>
        <label>${t('Preferred transport')}<select name="mode">${modeOptions(settings.mode)}</select></label>
        <label>${t('Date format')}<select name="locale"><option value="en">Device default</option><option value="hi">Hindi (India)</option></select></label>
        <button class="button outline small">${t('Save preferences')}</button></form><div id="dashboard-places"></div></details>`;
      const form=panel.querySelector('form');
      form.elements.locale.value=settings.locale;
      form.addEventListener('submit',event=>{
        event.preventDefault();
        submit(form.querySelector('button'),region,async()=>{
          const updated=await api('/preferences',Object.fromEntries(new FormData(form)),'PATCH');
          preferDateLocale(updated.locale);
          drawMeetings();
          status(region,'Preferences saved.');
        });
      });
      function showPlaces(places) {
        const container=panel.querySelector('#dashboard-places');
        container.innerHTML=places.length ? places.map(place=>`<div class="strip"><span>${esc(place.label)}</span>
          <button class="button outline small" type="button" data-place="${esc(place.id)}" aria-label="Remove ${esc(place.label)}">Remove</button></div>`).join('')
          : '<p class="state-note">Save a private place from a meeting room to see it here.</p>';
      }
      panel.addEventListener('click',event=>{
        const button=event.target.closest('[data-place]');
        if (button) submit(button,region,async()=>{
          const updated=await api('/preferences/places/'+encodeURIComponent(button.dataset.place),{},'DELETE');
          showPlaces(updated.places);
          status(region,'Saved place removed.');
        });
      });
      showPlaces(settings.places);
      await wireCalendarSync(panel,region);
    }
  } catch (error) { status(region,error.message,true); }
}

async function wireCalendarSync(panel, region) {
  const path='/calendar/subscription';
  const initial=await api(path);
  const details=document.createElement('details');
  details.className='panel room-settings';
  details.id='calendar-sync';
  details.open=location.hash==='#calendar-sync';
  panel.append(details);
  if (details.open) details.scrollIntoView({block:'start'});
  let active=initial.active, url='';
  const draw=()=>{
    details.innerHTML=`<summary>${t('Calendar sync')}</summary>
      <p class="state-note">${t('Subscribe from Google Calendar, Apple Calendar or Outlook. Calendar apps choose when to refresh.')}</p>
      <p class="state-note">${t('Anyone with the link can see meeting titles, times and venues. Keep the link private.')}</p>
      <div class="actions"><button type="button" class="button outline small" data-calendar="create">${t(active?'Replace subscription link':'Create subscription link')}</button>
      ${active ? `<button type="button" class="button outline small" data-calendar="revoke">${t('Turn off calendar sync')}</button>` : ''}</div>
      ${url ? `<label class="field below">${t('Private calendar URL')}<input type="url" readonly value="${esc(url)}"></label>
        <div class="actions"><button type="button" class="button outline small" data-calendar="copy">${t('Copy subscription link')}</button>
        <a class="button outline small" href="${esc(url.replace(/^https?:/,'webcal:'))}">${t('Open in calendar app')}</a></div>` : ''}`;
  };
  details.addEventListener('click',event=>{
    const button=event.target.closest('[data-calendar]');
    if (!button) return;
    const action=button.dataset.calendar;
    if (action==='create' && active && !confirm(t('Replace the link? Existing calendar subscriptions will stop updating.'))) return;
    submit(button,region,async()=>{
      if (action==='copy') {
        await navigator.clipboard.writeText(url);
        status(region,'Calendar link copied.');
        return;
      }
      if (action==='revoke') {
        await api(path,{},'DELETE');
        active=false;
        url='';
        status(region,'Calendar sync is off.');
      } else {
        url=(await api(path,{})).url;
        active=true;
      }
      draw();
      details.querySelector('[data-calendar='+ (url ? 'copy' : 'create')+']')?.focus();
    });
  });
  draw();
}

export function createForm() {
  return `<form id="create-room" class="form" method="post">
    <label>${t('Meeting name')}<input name="title" placeholder="Saturday coffee" required maxlength="100"></label>
    <label>${t('Your display name')}<input name="name" autocomplete="nickname" required maxlength="60"></label>
    <details class="room-settings"><summary>Budget currency</summary><label>Room currency
      <select name="currency"><option>INR</option><option>USD</option><option>EUR</option><option>GBP</option></select></label></details>
    <button class="button primary">${t('Create room')} ${icon('arrow',16)}</button></form>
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
  api('/preferences').then(settings=>{
    if (settings.name && !form.elements.name.value) form.elements.name.value=settings.name;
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
    <div class="auth-card"><form id="join-room" class="form" method="post"><label>${t('Your display name')}<input name="name" required maxlength="60" autocomplete="nickname"></label>
    <button class="button primary">${t('Join meeting')} ${icon('arrow',16)}</button></form><p class="status" role="status"></p></div></div>`;
  const form=root.querySelector('form'), region=root.querySelector('.status');
  form.addEventListener('submit',event=>{
    event.preventDefault();
    submit(form.querySelector('button'),region,async()=>{
      const room=await api('/rooms/join',{token,name:new FormData(form).get('name')});
      go('/meetings/'+room.id);
    });
  });
}

function mapLinks(point) {
  const target=encodeURIComponent(point.join(','));
  return `<a class="button outline small" href="https://www.google.com/maps/dir/?api=1&amp;travelmode=transit&amp;destination=${target}" target="_blank" rel="noopener noreferrer">${t('Transit in Google Maps')} ↗</a>
    <a class="button outline small" href="https://www.google.com/maps/@?api=1&amp;map_action=map&amp;layer=traffic&amp;zoom=13&amp;center=${target}" target="_blank" rel="noopener noreferrer">${t('Traffic in Google Maps')} ↗</a>`;
}

function passport(room, providers) {
  if (!room.final) return '<p class="state-note">The Meeting Passport is available when the host finalizes a venue and time.</p>';
  const position = room.final.point.map(Number).join(',');
  const arrivalBuffer=room.final.arrivalBuffer ?? 5;
  const next=room.final.nextWhen;
  const departure=room.final.nextDeparture;
  const canReschedule=room.isHost && !room.closed && Date.parse(room.final.when)>Date.now();
  const alternatives=(room.results?.candidates || []).filter(candidate=>candidate.id!==room.final.id);
  const myMode=room.participants.find(p=>p.id===room.self)?.mode;
  return `<section class="panel passport"><h2>${t('Meeting Passport')}</h2><p><strong>${esc(room.final.name)}</strong><br>${esc(dateText(next || room.final.when))}</p>
    ${room.final.cancelled ? '<p role="status">This meeting was cancelled.</p>' : `<p>${room.final.duration || 60} minutes${room.final.occurrences > 1 ? ` · ${room.final.occurrences} weekly meetings (fixed UTC time)` : ''}</p>
    ${next && departure ? `<ol class="departure-timeline"><li>${t('Leave at')} <strong>${esc(dateText(departure))}</strong></li>
    ${room.final.travelMinutes != null ? `<li>Allow about ${Math.ceil(room.final.travelMinutes)} minutes for travel</li>` : ''}
    <li>${t('Arrive at')} <strong>${esc(dateText(Date.parse(next)-arrivalBuffer*60000))}</strong></li></ol>` : ''}`}
    <p class="state-note">${esc(room.final.source)}</p>
    <div class="actions"><a class="button primary small" href="/api/v1/rooms/${esc(room.id)}/calendar">${t('Download calendar')}</a>
    <a class="button outline small" href="/meetings#calendar-sync">${t('Calendar sync')}</a>
    <a class="button outline small" href="https://www.google.com/maps/search/?api=1&amp;query=${encodeURIComponent(position)}" target="_blank" rel="noopener noreferrer">Open in Google Maps ↗</a>
    <button class="button outline small" type="button" data-action="passport-qr">Itinerary QR</button>
    <button class="button outline small" type="button" data-action="share-passport">${t('Share meeting details')}</button>
    ${room.isHost ? '<button class="button outline small" type="button" data-action="repeat">Repeat with this group</button>' : ''}
    ${room.isHost && !room.closed ? '<button class="button outline small" type="button" data-action="close">Cancel meeting</button>' : ''}
    </div><div data-qr-output></div>
    ${canReschedule ? `<details class="room-settings"><summary>Reschedule meeting</summary>
      <form id="reschedule-form" class="form">
      <label>New meeting time<input name="when" type="datetime-local" value="${dateValue(room.final.when)}" required></label>
      <label>Meeting venue<select name="candidate"><option value="">Keep ${esc(room.final.name)}</option>
        ${alternatives.map(candidate=>`<option value="${esc(candidate.id)}">${esc(candidate.name)}</option>`).join('')}</select></label>
      <div class="controls"><label>Duration in minutes<input name="duration" type="number" min="15" max="480" value="${room.final.duration||60}" required></label>
      <label>Weekly occurrences<input name="occurrences" type="number" min="1" max="12" value="${room.final.occurrences||1}" required></label></div>
      <label>Minutes to arrive early<input name="arrival_buffer" type="number" min="0" max="60" value="${arrivalBuffer}" required></label>
      <p class="state-note">Changing the venue clears old departure estimates. Check the timetable again for a new metro trip.</p>
      <button class="button outline small">Save new plan</button></form></details>` : ''}
    ${room.final.cancelled ? '' : `<details class="room-settings"><summary>${t('Get directions')}</summary>
      <label class="field">${t('Route type')}<select id="passport-kind">
        <option value="standard">${t('Road route')}</option><option value="transit" ${myMode==='metro'?'selected':''}>${t('Metro timetable')}</option>
        ${providers.liveTraffic ? `<option value="traffic">${t('Live traffic')}</option>` : ''}</select></label>
      <label>${t('Transport')}<select id="passport-mode">${modeOptions(room.participants.find(p=>p.id===room.self)?.mode)}</select></label>
      <div class="controls"><label>Starting latitude<input id="passport-lat" type="number" min="-90" max="90" step="any" placeholder="Use current location"></label>
      <label>Starting longitude<input id="passport-lon" type="number" min="-180" max="180" step="any" placeholder="Use current location"></label></div>
      <button type="button" class="button outline small" data-action="final-directions">${t('Find my route')}</button>
      <div class="actions below">${mapLinks(room.final.point)}</div></details>
      <div id="forecast-control"></div>`}</section>`;
}

export async function roomPage(id, tab) {
  if (!/^[a-f0-9-]{36}$/.test(id)) {
    root.innerHTML=`<div class="wrap article">${heading('Meeting unavailable','Open the invitation link to join a meeting.')}</div>`;
    return;
  }
  const path='/rooms/'+id;
  let room, chosen, street, invitation='', active=false;
  let providerInfo={}, mapLoading, journeyKey, journeyDetails, profile={places:[]}, online=new Set(), animation;
  try { invitation=sessionStorage.getItem('meethalf-invite:'+id)||''; } catch {}
  root.innerHTML=`<div class="wrap workbench">
    <div class="page-heading"><a class="text-link" href="/meetings">${icon('left',15)} My meetings</a><h1 id="room-title">Opening meeting…</h1></div>
    <div class="strip"><span class="room-status micro" id="connection">${t('Connecting')}</span><span class="state-note" id="room-context"></span></div>
    <p class="status" id="room-status" role="status"></p>
    <div class="work-grid"><div id="meeting-map">
      <div class="strip"><h2>${t('Meeting map')}</h2><span class="state-note" id="map-credit">Street data © OpenStreetMap contributors</span></div>
      <div id="street-panel">
        <div class="street-map" id="street-map" aria-label="Interactive street map"></div>
        <button type="button" class="button outline small" data-action="street" hidden>${t('Retry street map')}</button>
        <div class="actions below" id="street-picks">
          <button type="button" class="button outline small" data-action="pin-origin">${t('Place my origin')}</button>
          <button type="button" class="button outline small" data-action="pin-venue" hidden>${t('Place a venue')}</button>
        </div><p class="status" role="status" id="street-status"></p>
      </div>
      <div id="journey-details" class="below" aria-live="polite"></div>
      <div class="below" id="passport"></div><div class="below" id="room-host"></div></div>
    <div class="panel" id="meeting-group">
      <h2>${t('Participants')}</h2><ul id="room-people" class="people"></ul>
      <button type="button" class="button outline small" data-action="leave" hidden>${t('Leave meeting')}</button>
      <details class="room-settings" open id="origin-section" hidden><summary>${t('Your private starting point')}</summary>
      <form class="form" id="start-form" method="post"><div class="controls">
      <label>${t('Latitude')}<input name="lat" type="number" step="any" min="-90" max="90" required></label>
      <label>${t('Longitude')}<input name="lon" type="number" step="any" min="-180" max="180" required></label>
      <label>${t('Transport')}<select name="mode" aria-label="Transport">${modeOptions('drive',true)}</select></label>
      <label>Maximum minutes<input name="limit" type="number" min="1" max="360" placeholder="Any"></label></div>
      <details class="room-settings"><summary>Transport budget</summary><div class="controls">
      <label>Estimated cost per km (<span data-room-currency></span>)<input name="cost" type="number" min="0" max="100000" step="0.01"></label>
      <label>Maximum one-way cost (<span data-room-currency></span>)<input name="budget" type="number" min="0" max="1000000" step="0.01"></label></div>
      <p class="state-note">Use your own rate. Estimates cover transport only.</p></details>
      <div class="actions"><button type="button" class="button outline small" data-action="position">${icon('pinpoint',15)} Use my location</button>
      <button type="button" class="button outline small" data-action="clear">${t('Clear origin')}</button>
      <button type="button" class="button outline small" data-action="reverse" hidden>Look up address at pin</button></div>
      <label class="check"><input name="consent" type="checkbox" required> Use my origin for this meeting’s travel estimates.</label>
      <button class="button primary">${t('Save origin and mark ready')}</button></form>
      <form class="form" id="geocode-form" method="post" hidden><label>${t('Find an address')}<input name="address" maxlength="180" required minlength="3"></label><button class="button outline small">${t('Search address')}</button><div id="geocode-options"></div></form>
      <form class="form" id="saved-origin-form" method="post"><label>Place name<input name="label" maxlength="60" required placeholder="Home"></label>
      <div class="actions"><button class="button outline small">Save my private place</button></div>
      <div id="saved-origins"></div></form>
      </details><p class="state-note" id="origin-retention" hidden>Starting points were cleared when the room closed for changes.</p>
      <details class="room-settings" id="schedule-panel" hidden><summary>${t('Find a time that works')}</summary>
        <form class="form" id="availability-form" method="post">
          <div id="availability-windows"></div>
          <div class="actions"><button class="button outline small">${t('Save availability')}</button>
            <button type="button" class="button outline small" data-action="add-window">${t('Add time window')}</button>
            <button type="button" class="button outline small" data-action="clear-availability">${t('Clear availability')}</button></div>
        </form><div id="availability-summary" aria-live="polite"></div>
      </details>
      <div id="room-results"></div></div></div>
      <nav class="room-quick-nav" aria-label="Meeting sections"><a href="#meeting-map">Map</a><a href="#meeting-group">Group</a><a href="#room-results">Venues</a></nav>
    </div>`;
  const region=root.querySelector('#room-status'), connection=root.querySelector('#connection');
  const origin=root.querySelector('#start-form'), host=root.querySelector('#room-host');
  const results=root.querySelector('#room-results'), address=root.querySelector('#geocode-form');
  address.style.display='none';
  const availability=root.querySelector('#availability-form');
  const windowList=root.querySelector('#availability-windows');
  let dirty=false, availabilityDirty=false, geocodes=[];
  const own = () => room.participants.find(p=>p.id===room.self);
  const locked = () => room.closed || room.final;
  const inviteLink = () => location.origin + '/join/' + invitation;

  function localPlaces() {
    try { return JSON.parse(localStorage.getItem('meethalf-places:'+room.self)) || []; }
    catch { return []; }
  }

  function readPlaces() {
    return [...profile.places, ...localPlaces().map((place, localIndex)=>({...place,localIndex}))];
  }

  function renderPlaces() {
    root.querySelector('#saved-origins').innerHTML=readPlaces().map((place,index)=>`<div class="actions">
      <button type="button" data-action="use-saved-place" data-place="${index}" class="button outline small">Use ${esc(place.label)}${place.id ? '' : ' (this device)'}</button>
      <button type="button" data-action="delete-saved-place" data-place="${index}" class="button outline small" aria-label="Delete ${esc(place.label)}">Remove</button></div>`).join('');
  }

  function renderForecastControl() {
    const forecast=root.querySelector('#forecast-control');
    if (forecast && providerInfo.weather) forecast.innerHTML=`<button type="button" class="button outline small" data-action="forecast">${t('Check venue weather')}</button>
      <p class="state-note" id="venue-forecast" aria-live="polite"></p>`;
  }

  function addWindow(window) {
    const row=document.createElement('fieldset');
    row.className='controls';
    row.innerHTML=`<legend>Availability window</legend>
      <label>From<input name="availableFrom" type="datetime-local" required></label>
      <label>Until<input name="availableUntil" type="datetime-local" required></label>
      <button type="button" class="button outline small" data-action="remove-window">Remove window</button>`;
    if (window) {
      row.querySelector('[name=availableFrom]').value=dateValue(window[0]);
      row.querySelector('[name=availableUntil]').value=dateValue(window[1]);
    }
    windowList.append(row);
  }

  function renderAvailability() {
    const schedule=room.availability;
    root.querySelector('#schedule-panel').hidden=!schedule || Boolean(locked());
    if (!schedule || locked()) return;
    if (!availabilityDirty) {
      windowList.replaceChildren();
      const windows=schedule.windows || (schedule.self ? [schedule.self] : []);
      for (const window of windows.length ? windows : [null]) addWindow(window);
    }
    root.querySelector('#availability-summary').innerHTML=`<p class="state-note">${schedule.responses} of ${room.participants.length} participants shared upcoming availability.</p>
      ${schedule.common.length ? `<ul>${schedule.common.map(([start,end],index)=>`<li>${esc(dateText(start))} to ${esc(dateText(end))}
        ${room.isHost && room.results?.candidates?.length ? ` <button type="button" class="button small outline" data-action="use-overlap" data-window="${index}">Use this time</button>` : ''}</li>`).join('')}</ul>`
        : schedule.responses>1 ? '<p class="state-note">The submitted windows do not overlap yet.</p>' : ''}`;
  }

  function syncOrigin(force = false) {
    if (dirty && !force) return;
    const person=own();
    origin.elements.lat.value=person.point?.[0] ?? '';
    origin.elements.lon.value=person.point?.[1] ?? '';
    origin.elements.mode.value=person.hasOrigin || person.mode!=='drive' ? person.mode : profile.mode || person.mode;
    origin.elements.limit.value=person.limit ?? '';
    origin.elements.cost.value=person.costPerKm ?? '';
    origin.elements.budget.value=person.budget ?? '';
    origin.elements.consent.checked=person.hasOrigin && Boolean(person.point);
    dirty=false;
  }

  function renderHost() {
    if (!room.isHost || locked()) {
      host.innerHTML=room.isHost && room.closed && !room.final ?
        `<button class="button outline" type="button" data-action="reopen">${t('Reopen room')}</button>` : '';
      return;
    }
    const settings=room.results || room.template || {};
    const selection=host.querySelector('[name=preset]')?.value || settings.preset || 'balanced';
    const category=host.querySelector('#rank-form [name=category]')?.value ?? settings.category ?? '';
    const wheelchair=host.querySelector('[name=wheelchair]')?.checked ?? settings.wheelchair;
    const openOnly=host.querySelector('[name=open_only]')?.checked ?? settings.openOnly;
    const indoorOnly=host.querySelector('[name=indoor_only]')?.checked ?? settings.indoorOnly;
    const freeEntry=host.querySelector('[name=free_entry]')?.checked ?? settings.freeEntry;
    const timeLocked=room.results?.usesMetro || room.results?.openOnly;
    const planned=host.querySelector('[name=scheduled_at]')?.value || dateValue(settings.scheduledAt || undefined);
    const meetingTime=timeLocked ? dateValue(room.results.scheduledAt) : host.querySelector('[name=when]')?.value || planned;
    const finalVenue=host.querySelector('#final-form [name=candidate]')?.value || '';
    const duration=host.querySelector('[name=duration]')?.value || room.template?.duration || 60;
    const occurrences=host.querySelector('[name=occurrences]')?.value || room.template?.occurrences || 1;
    const rankBuffer=host.querySelector('[name=rank_buffer]')?.value ?? settings.arrivalBuffer ?? 5;
    const arrivalBuffer=room.results?.usesMetro ? room.results.arrivalBuffer :
      host.querySelector('[name=arrival_buffer]')?.value ?? rankBuffer;
    const venueOpen=host.querySelector('details')?.open;
    const existingVenue = Object.fromEntries(new FormData(host.querySelector('#venue-form') || document.createElement('form')));
    host.innerHTML=`<section class="panel"><h2>${t('Host controls')}</h2>
      <div class="actions"><button type="button" class="button outline small" data-action="invite">${invitation?'Replace invitation':'Create invitation'}</button>
      ${invitation ? '<button type="button" class="button outline small" data-action="copy">Copy invitation</button><button type="button" class="button outline small" data-action="invite-qr">Invitation QR</button>' : ''}
      <button type="button" class="button outline small" data-action="repeat">Repeat with this group</button>
      <button type="button" class="button outline small" data-action="close">${t('Close room')}</button></div>
      ${invitation?`<p class="invite"><a href="${esc(inviteLink())}">${esc(inviteLink())}</a></p><div data-qr-output></div>`:''}
      <form class="form" id="rename-form" method="post"><label>${t('Meeting name')}<input name="title" required maxlength="100" value="${esc(room.title)}"></label>
      <button class="button outline small">Rename room</button></form>
      <details class="room-settings" ${venueOpen ? 'open' : ''}><summary>Add a venue by coordinates</summary>
      <form class="form" id="venue-form" method="post"><label>Venue name<input name="name" required maxlength="80" value="${esc(existingVenue.name)}"></label>
      <div class="controls"><label>${t('Latitude')}<input name="lat" type="number" required step="any" min="-90" max="90" value="${esc(existingVenue.lat)}"></label>
      <label>${t('Longitude')}<input name="lon" type="number" required step="any" min="-180" max="180" value="${esc(existingVenue.lon)}"></label></div>
      <label>Category<select name="category">${categories.replace('Any seating venue','Custom point')}</select></label>
      <label>Known opening hours<input name="hours" maxlength="240" placeholder="24/7 or Mo-Fr 09:00-18:00" value="${esc(existingVenue.hours)}"></label>
      <label class="check"><input type="checkbox" name="accessible" ${existingVenue.accessible?'checked':''}> Confirmed wheelchair-accessible venue</label>
      <label class="check"><input type="checkbox" name="indoor_seating" ${existingVenue.indoor_seating?'checked':''}> Confirmed indoor seating</label>
      <label class="check"><input type="checkbox" name="venue_free_entry" ${existingVenue.venue_free_entry?'checked':''}> Confirmed free entry</label>
      <button class="button outline small">Add venue</button></form>
      <p class="state-note">${room.manual.length ? room.manual.map(v=>esc(v.name)).join(' · ') : 'Add alternatives by coordinates or use the configured venue provider.'}</p></details>
      <form class="form" id="rank-form" method="post"><label>${t('Optimization')}<select name="preset">${presets}<option value="budget">Lowest estimated transport cost</option></select></label>
      <label>${t('Venue category')}<select name="category">${categories}</select></label>
      <div class="controls"><label>Planned time at venue<input name="scheduled_at" type="datetime-local" value="${esc(planned)}"></label>
      <label>Minutes to arrive early<input name="rank_buffer" type="number" min="0" max="60" value="${esc(rankBuffer)}" required></label></div>
      <p class="state-note">Time uses your device’s time zone. Metro comparisons use the published timetable for this time and allow changes at the same stop.</p>
      <label class="check"><input type="checkbox" name="wheelchair" ${wheelchair?'checked':''}> Match known wheelchair-accessible venues only</label>
      <label class="check"><input type="checkbox" name="open_only" ${openOnly?'checked':''}> Listed as open at the planned time</label>
      <label class="check"><input type="checkbox" name="indoor_only" ${indoorOnly?'checked':''}> Known indoor seating</label>
      <label class="check"><input type="checkbox" name="free_entry" ${freeEntry?'checked':''}> Known free entry</label>
      <button class="button primary">${t('Compare venues')} ${icon('arrow',15)}</button></form>
      ${room.results?.candidates?.length ? `<form class="form" id="final-form" method="post">
      <label>${t('Meeting time')}<input type="datetime-local" name="when" value="${esc(meetingTime)}" ${timeLocked?'readonly':''} required></label>
      <div class="controls"><label>Duration in minutes<input type="number" name="duration" min="15" max="480" value="${esc(duration)}" required></label>
      <label>Weekly occurrences, including the first<input type="number" name="occurrences" min="1" max="12" value="${esc(occurrences)}" required></label></div>
      <label>Arrive this many minutes early<input type="number" name="arrival_buffer" min="0" max="60" value="${esc(arrivalBuffer)}" ${room.results.usesMetro?'readonly':''} required></label>
      ${timeLocked ? '<p class="state-note">Compare again to change the planned time for this result.</p>' : ''}
      <label>${t('Final venue')}<select name="candidate"><option value="">Most votes · ranking breaks ties</option>
      ${room.results.candidates.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select></label><button class="button outline">${t('Finalize meeting')}</button></form>`:''}
      </section>`;
    host.querySelector('[name=preset]').value=selection;
    host.querySelector('#rank-form [name=category]').value=category;
    host.querySelector('#venue-form [name=category]').value=existingVenue.category || '';
    const finalSelect=host.querySelector('#final-form [name=candidate]');
    if (finalSelect && [...finalSelect.options].some(option=>option.value===finalVenue)) finalSelect.value=finalVenue;
  }

  function renderResults() {
    const candidates=room.results?.candidates || [];
    const totals={};
    for (const value of Object.values(room.votes)) totals[value]=(totals[value]||0)+1;
    if (!candidates.some(c=>c.id===chosen)) chosen=candidates[0]?.id;
    const candidate=candidates.find(c=>c.id===chosen);
    const key=JSON.stringify(room.closed ? null : room.final ? [room.final.id] : [chosen,own().point,own().mode]);
    if (key!==journeyKey) {
      journeyKey=key;
      journeyDetails=null;
      cancelAnimationFrame(animation);
      root.querySelector('#journey-details').replaceChildren();
      street?.setRoute(null);
      street?.setRings?.(null);
    }
    results.innerHTML=room.results ? `<h3 class="below">${t('Recommended venues')}</h3><p class="state-note">${esc(room.results.source)}</p>
      ${!candidates.length ? '<p>None of the venues fit the current travel, budget, or accessibility limits. Update the filters or pin another venue.</p>' : ''}
      <div class="results">${choicesHtml(candidates.slice(0,6),chosen,totals)}</div>
      ${candidates.length>6 ? `<details class="room-settings" ${candidates.findIndex(c=>c.id===chosen)>=6?'open':''}>
        <summary>Show ${candidates.length-6} more venues</summary><div class="results">${choicesHtml(candidates.slice(6),chosen,totals,6)}</div></details>` : ''}
      ${candidate ? `<section class="room-settings"><h3>${esc(candidate.name)}</h3>
        ${candidate.address ? `<p>${esc(candidate.address)}</p>` : ''}
        <p class="state-note">Wheelchair access ${candidate.accessible===true?'reported as accessible':candidate.accessible===false?'reported as unavailable':'unverified'}.</p>
        ${candidate.hours ? `<p class="state-note">Hours as listed · ${esc(candidate.hours)}</p>` : ''}
        ${!room.final && candidate.openAtMeeting!=null ? `<p class="state-note">${candidate.openAtMeeting?'Listed as open at the planned time':'Listed as closed at the planned time'}</p>` : ''}
        ${candidate.indoorSeating==='yes' || candidate.outdoorSeating==='yes' || candidate.seats ? `<p class="state-note">Listed seating · ${[candidate.indoorSeating==='yes'&&'indoor',candidate.outdoorSeating==='yes'&&'outdoor',candidate.seats&&esc(candidate.seats)+' seats'].filter(Boolean).join(' · ')}</p>` : ''}
        ${candidate.entryCharge || candidate.entryFee==='no' || candidate.entryFee==='yes' ? `<p class="state-note">Entry · ${esc(candidate.entryCharge || (candidate.entryFee==='no'?'free entry listed':'fee listed'))}</p>` : ''}
        ${candidate.phone ? `<p class="state-note">${esc(candidate.phone)}</p>` : ''}
        ${candidate.website ? `<a class="text-link" href="${esc(candidate.website)}" target="_blank" rel="noopener noreferrer">Venue website ↗</a>` : ''}
        ${candidate.groupCost != null ? `<p class="state-note">Estimated group transport · ${esc(room.currency)} ${candidate.groupCost.toFixed(2)}</p>` : ''}
        ${candidate.id.startsWith('osm-') ? `<p class="state-note">${candidate.cachedVenue?'Saved venue listing · ':''}© OpenStreetMap contributors</p>` : ''}</section>` : ''}
      ${candidate && !locked() ? `<button type="button" class="button primary small below" data-action="vote">${t(room.votes[room.self]===chosen ? 'Your vote is here' : 'Vote for this venue')}</button>` : ''}
      ${candidate && !locked() && own().point ? `<div class="actions"><button class="button outline small" type="button" data-action="directions">${t('Show my route')}</button>
      <button class="button outline small" type="button" data-action="transit">${t('Plan a metro trip')}</button>
      ${providerInfo.liveTraffic ? `<button class="button outline small" type="button" data-action="traffic">${t('Check live traffic')}</button>` : ''}
      ${providerInfo.roadGeometry && !providerInfo.googleMapsKey && own().mode!=='metro' ? `<button class="button outline small" type="button" data-action="rings">${t('Show travel-time rings')}</button>` : ''}
      </div><div class="actions below">${mapLinks(candidate.point)}</div>` : ''}
      ${receipt(candidate,room.participants,candidates.filter(c=>c.id!==chosen),false)}
      ${candidate ? `<details class="room-settings"><summary>Fairness Radar and what-if comparison</summary>
        <canvas class="fairness-radar" width="320" height="170" aria-label="Relative travel effort chart. Exact values appear in the fairness receipt." role="img"></canvas>
        <p class="state-note">Closer to the center means a lower travel cost on that measure.</p>
        <form id="what-if" class="form"><div class="controls">
        ${fairnessMetrics.map(([key,label])=>`<label>${label} importance<input type="number" name="${key}" value="1" min="0" max="100" required></label>`).join('')}
        </div><button class="button outline small">Try these weights</button><output aria-live="polite"></output></form>
      </details>
      <details class="room-settings"><summary>Recommendation steps</summary>
        <ol><li>Use each participant’s private starting point and selected mode.</li>
        <li>Search public venues across the area between participants and include places pinned by the host.</li>
        <li>Calculate a travel-time matrix for ${room.results.candidateCount ?? (candidates.length+Object.keys(room.results.rejected).length)} venues.</li>
        <li>Filter by reachability, travel limits, accessibility and any supplied budgets.</li>
        <li>Rank ${candidates.length} eligible venues with the host’s optimization setting.</li></ol></details>` : ''}
      ${Object.keys(room.results.rejected).length ? `<p class="state-note">Excluded venues · ${Object.values(room.results.rejected).map(esc).join(' · ')}</p>`:''}` :
      '<p class="state-note below">Recommendations appear after the host compares venues.</p>';
    street?.update({origin:own(),venues:[...candidates.slice(0,6),...(candidate ? [candidate] : []),...room.manual],chosen,final:room.final});
    if (candidate) drawRadar(results.querySelector('canvas'),candidate,candidates);
  }

  function render(incoming) {
    if (room && incoming.version <= room.version) return;
    room=incoming;
    document.title=room.title+' · MeetHalf';
    root.querySelector('#room-title').textContent=room.title;
    for (const element of root.querySelectorAll('[data-room-currency]')) element.textContent=room.currency;
    root.querySelector('#room-context').textContent=t(room.closed?'Closed':room.final?'Finalized':'Open')+' · '+dateText(room.expires*1000);
    root.querySelector('#room-people').innerHTML=room.participants.map(p=>`<li><i class="legend-dot" style="--route:${esc(p.color)}"></i><span><b>${esc(p.name)}${p.id===room.self?' (you)':''}</b>
      <small>${locked()?'Origin cleared':p.hasOrigin?'Origin saved':'Waiting for origin'}</small></span>
      <span><span>${t(room.closed?'Closed':room.final?'Plan set':p.ready?'Ready':'Waiting')}</span>
      <small data-online="${esc(p.id)}">${t(online.has(p.id)?'Online':'Offline')}</small>
      ${room.votes[p.id] ? '<small>Voted</small>' : ''}
      ${room.isHost && !locked() && p.id!==room.self ? `<button type="button" class="button outline small" data-action="remove-member" data-member="${esc(p.id)}" aria-label="Remove ${esc(p.name)}">Remove</button>` : ''}</span></li>`).join('');
    root.querySelector('[data-action=leave]').hidden=room.isHost;
    root.querySelector('#origin-section').hidden=Boolean(locked());
    root.querySelector('#origin-retention').hidden=!locked();
    root.querySelector('#street-picks').hidden=Boolean(locked());
    root.querySelector('[data-action=pin-venue]').hidden=!room.isHost;
    for (const input of origin.elements) input.disabled=Boolean(locked());
    syncOrigin();
    renderHost();
    renderResults();
    renderAvailability();
    renderPlaces();
    root.querySelector('#passport').innerHTML=room.final ? passport(room,providerInfo) : '';
    renderForecastControl();
    if (tab==='itinerary' && room.final) root.querySelector('#passport').scrollIntoView({block:'nearest'});
  }
  async function fetchRoom() {
    try { render(await api(path)); }
    catch (error) { status(region,error.message,true); connection.textContent='Unavailable'; }
  }
  try { render(await api(path)); active=true; }
  catch (error) {
    root.innerHTML=`<div class="wrap article">${heading('Meeting unavailable',esc(error.message))}<a class="button outline" href="/meetings">${t('My meetings')}</a></div>`;
    return;
  }

  api('/preferences').then(settings=>{
    profile=settings;
    preferDateLocale(settings.locale);
    renderPlaces();
    syncOrigin();
  }).catch(()=>{});
  async function refreshPresence() {
    if (!active || document.visibilityState==='hidden' || room.closed) return;
    try {
      online=new Set((await api(path+'/presence',{})).online);
      for (const label of root.querySelectorAll('[data-online]')) {
        label.textContent=t(online.has(label.dataset.online) ? 'Online' : 'Offline');
      }
    } catch {
      for (const label of root.querySelectorAll('[data-online]')) label.textContent='Presence unavailable';
    }
  }
  const presenceInterval=setInterval(refreshPresence,25000);
  refreshPresence();

  const providersReady=api('/providers/status').then(info=>{
    providerInfo=info;
    if (room.final) root.querySelector('#passport').innerHTML=passport(room,providerInfo);
    if (info.geocoding && !locked()) { address.hidden=false; address.style.display=''; }
    root.querySelector('[data-action=reverse]').hidden=!info.geocoding;
    renderResults();
    renderForecastControl();
  }).catch(()=>{});

  async function openMap() {
    await providersReady;
    const toggle=root.querySelector('[data-action=street]');
    const mapElement=root.querySelector('#street-map');
    const streetStatus=root.querySelector('#street-status');
    const report=message=>status(streetStatus,message);
    toggle.hidden=true;
    mapElement.hidden=false;
    const handlers={
      initial:own().point || room.final?.point || room.manual[0]?.point,
      picked:(target,point)=>{
        if (locked()) return;
        const form=target==='origin'?origin:host.querySelector('#venue-form');
        if (!form) return;
        if (target==='venue') form.closest('details').open=true;
        else dirty=true;
        [form.elements.lat.value,form.elements.lon.value]=point;
        report(target==='origin'?'Review and save your origin.':'Enter a venue name and save it.');
      }
    };
    async function loadMap() {
      const container=root.querySelector('#street-map');
      if (providerInfo.googleMapsKey) {
        try {
          const googleMap=await createGoogleMap(container,report,handlers,providerInfo.googleMapsKey);
          root.querySelector('#map-credit').textContent='Google Maps';
          return googleMap;
        } catch {
          container.replaceChildren();
          report('Google Maps could not load. Trying the OpenStreetMap view.');
        }
      }
      return createStreetMap(container,report,handlers);
    }
    try {
      if (!street) {
        mapLoading ||= loadMap();
        street=await mapLoading;
      }
      street.resize();
      renderResults();
    } catch {
      mapElement.hidden=true;
      toggle.hidden=false;
      const message='The street map could not load. You can still search addresses and use the venue list.';
      report(message);
      throw new Error(message);
    } finally { mapLoading=null; }
  }

  function currentLocation() {
    return new Promise((resolve,reject)=>{
      if (!navigator.geolocation) {reject(new Error('Enter your starting coordinates. Location is unavailable.'));return;}
      navigator.geolocation.getCurrentPosition(({coords})=>resolve([coords.latitude,coords.longitude]),
        ()=>reject(new Error('Could not get your current location. Enter your starting coordinates.')),
        {maximumAge:0,timeout:10000});
    });
  }

  function renderJourney(details) {
    journeyDetails=details;
    const region=root.querySelector('#journey-details');
    const rail=details.transit;
    const legs=rail?.legs || (rail ? [rail] : []);
    region.innerHTML=`<p><strong>${Number.isFinite(details.minutes) ? Math.ceil(details.minutes)+' min' : t('Duration unavailable')}${Number.isFinite(details.kilometers) ? ' · '+details.kilometers.toFixed(1)+' km' : ''}</strong> · ${esc(t(details.source))}</p>
      ${rail ? `<h3>${t('Metro details')} · ${esc(details.network)}</h3><ol class="departure-timeline">
        <li>${t('Leave at')} ${esc(dateText(rail.leave))}</li>
        ${legs.map(leg=>`<li>${t('Board at')} <strong>${esc(leg.board)}</strong> · ${esc(dateText(leg.departure))} · ${esc(leg.line)}</li>
        <li>${t('Get off at')} <strong>${esc(leg.alight)}</strong> · ${esc(dateText(leg.arrival))}</li>`).join('')}
        <li>${t('Arrive at')} ${esc(dateText(rail.reach))}</li></ol>
        <p>${t('Estimated walking')} · ${rail.walkMinutes.join(' + ')} min</p>
        <p class="state-note">${t('Approximate walking times. The map shows the rail segment.')}
        <a href="https://github.com/reclaimchennai/India_GTFS" target="_blank" rel="noopener noreferrer">India Metro · OpenStreetMap (ODbL)</a></p>` : ''}
      ${Number.isFinite(details.trafficDelayMinutes) ? `<p>${t('Traffic delay')} · ${Math.round(details.trafficDelayMinutes)} min</p>` : ''}
      ${(details.warnings || []).map(warning=>`<p class="state-note">${esc(warning)}</p>`).join('')}
      ${details.geometry && street ? '<button type="button" class="button outline small" data-action="replay-route">Replay route on map</button>' : ''}
      ${Number.isFinite(details.kilometers) ? `<details class="room-settings"><summary>Estimate travel cost and emissions</summary>
        <form class="form" id="estimate-form"><div class="controls">
        <label>Your cost per km<input type="number" min="0" max="100000" name="price" step="any" placeholder="Optional"></label>
        <label>Grams of CO₂ per km<input type="number" min="0" max="100000" name="emissions" step="any" placeholder="Optional"></label>
        </div><button class="button outline small">Estimate one-way totals</button>
        <output class="state-note" aria-live="polite"></output></form></details>` : ''}`;
    street?.setRoute(details.geometry);
  }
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
  openMap().catch(()=>{});
  const themeWatcher=new MutationObserver(()=>street?.syncTheme());
  themeWatcher.observe(document.documentElement,{attributeFilter:['data-theme']});
  addEventListener('pagehide',()=>{active=false;cancelAnimationFrame(animation);clearInterval(heartbeat);clearInterval(polling);clearInterval(presenceInterval);clearTimeout(reconnect);socket?.close();stream?.close();street?.close();themeWatcher.disconnect();},{once:true});

  origin.addEventListener('input',()=>{dirty=true;});
  const placesForm=root.querySelector('#saved-origin-form');
  placesForm.addEventListener('submit',event=>{
    event.preventDefault();
    submit(placesForm.querySelector('button'),region,async()=>{
      const point=[origin.elements.lat.value,origin.elements.lon.value];
      if (!validPoint(point)) throw new Error('Choose starting coordinates before saving a place.');
      const label=placesForm.elements.label.value.trim();
      if (!label) throw new Error('Enter a place name.');
      profile=await api('/preferences/places',{label,point:point.map(Number),mode:origin.elements.mode.value,
        limit:Number(origin.elements.limit.value)||null});
      renderPlaces();
      placesForm.reset();
      status(region,'Place saved privately to your MeetHalf profile.');
    });
  });
  root.addEventListener('submit',event=>{
    if (event.target.id==='reschedule-form') {
      event.preventDefault();
      const form=event.target, data=new FormData(form);
      submit(form.querySelector('button'),region,async()=>{
        render(await api(path+'/schedule',{candidate:data.get('candidate')||null,
          when:new Date(data.get('when')).toISOString(),duration:Number(data.get('duration')),
          occurrences:Number(data.get('occurrences')),arrival_buffer:Number(data.get('arrival_buffer'))},'PATCH'));
        status(region,'Meeting updated. Calendar subscriptions will pick up the change on refresh.');
      });
      return;
    }
    if (event.target.id==='what-if') {
      event.preventDefault();
      const form=event.target, data=new FormData(form), candidates=room.results.candidates;
      const score=venue=>fairnessMetrics.reduce((total,[key])=>total+Number(data.get(key))*relativeEffort(venue,candidates,key),0);
      const best=[...candidates].sort((a,b)=>score(a)-score(b)||a.maximum-b.maximum||a.total-b.total)[0];
      form.querySelector('output').textContent=fairnessMetrics.some(([key])=>Number(data.get(key))>0) ?
        `Suggested venue · ${best.name}. Longest trip ${Math.ceil(best.maximum)} min. No votes changed.` : 'Give at least one measure a positive weight.';
      return;
    }
    if (event.target.id!=='estimate-form' || !journeyDetails) return;
    event.preventDefault();
    const form=event.target, data=new FormData(form), totals=[];
    for (const [field,unit] of [['price','in your currency'],['emissions','g CO₂']]) {
      if (data.get(field)!=='') totals.push((Number(data.get(field))*journeyDetails.kilometers).toFixed(2)+' '+unit);
    }
    form.querySelector('output').textContent=totals.length ? totals.join(' · ') : 'Enter at least one rate.';
  });
  availability.addEventListener('input',()=>{availabilityDirty=true;});
  availability.addEventListener('submit',event=>{
    event.preventDefault();
    const data=new FormData(availability);
    submit(availability.querySelector('button'),region,async()=>{
      const ends=data.getAll('availableUntil');
      const windows=data.getAll('availableFrom').map((start,index)=>[start,ends[index]].map(value=>new Date(value).toISOString()));
      const incoming=await api(path+'/availability/me',{windows},'PATCH');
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
        mode:data.get('mode'),limit:Number(data.get('limit'))||null,consent:data.has('consent'),ready:true,
        cost_per_km:data.get('cost')===''?null:Number(data.get('cost')),
        budget:data.get('budget')===''?null:Number(data.get('budget'))},'PATCH'));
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
      if (form.id==='rank-form') {
        const planned=data.get('scheduled_at') ? new Date(data.get('scheduled_at')) : null;
        render(await api(path+'/recommendations',{preset:data.get('preset'),category:data.get('category')||null,
          wheelchair:data.has('wheelchair'),scheduled_at:planned?.toISOString()??null,
          venue_utc_offset:planned ? -planned.getTimezoneOffset() : 0,arrival_buffer:Number(data.get('rank_buffer')),
          open_only:data.has('open_only'),indoor_only:data.has('indoor_only'),free_entry:data.has('free_entry')}));
        results.scrollIntoView({block:'start'});
      }
      if (form.id==='rename-form') render(await api(path,{title:data.get('title')},'PATCH'));
      if (form.id==='venue-form') {
        const incoming=await api(path+'/venues',{name:data.get('name'),category:data.get('category')||'Custom point',
          accessible:data.has('accessible')||null,indoor_seating:data.has('indoor_seating')||null,
          free_entry:data.has('venue_free_entry')||null,hours:data.get('hours')?.trim()||null,
          point:[Number(data.get('lat')),Number(data.get('lon'))]});
        form.reset(); render(incoming); status(region,'Venue added.');
      }
      if (form.id==='final-form') render(await api(path+'/finalize',{candidate:data.get('candidate')||null,
        when:new Date(data.get('when')).toISOString(),duration:Number(data.get('duration')),occurrences:Number(data.get('occurrences')),
        arrival_buffer:Number(data.get('arrival_buffer'))}));
    });
  });
  root.addEventListener('click',event=>{
    const option=event.target.closest('[data-candidate]');
    if (option) {
      chosen=option.dataset.candidate;
      renderResults();
      const selected=room.results.candidates.find(candidate=>candidate.id===chosen);
      if (selected) street?.center(selected.point);
      [...results.querySelectorAll('[data-candidate]')].find(el=>el.dataset.candidate===chosen)?.focus();
      return;
    }
    const addressButton=event.target.closest('[data-address]');
    if (addressButton) {
      const point=geocodes[+addressButton.dataset.address].point;
      [origin.elements.lat.value,origin.elements.lon.value]=point; dirty=true; return;
    }
    const button=event.target.closest('[data-action]');
    if (!button) return;
    const action=button.dataset.action;
    if (action==='add-window' || action==='remove-window') {
      if (action==='add-window' && windowList.children.length>=8) {
        status(region,'You can share up to eight windows.',true);
        return;
      }
      availabilityDirty=true;
      if (action==='add-window') {
        addWindow();
        windowList.lastElementChild.querySelector('input').focus();
      } else {
        button.closest('fieldset').remove();
        availability.querySelector('[data-action=add-window]').focus();
      }
      return;
    }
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
      const window=room.availability.common[Number(button.dataset.window)];
      if (input && window) {
        const rounded=Math.ceil(Date.parse(window[0])/60000)*60000;
        const duration=Number(host.querySelector('[name=duration]').value);
        if (duration && rounded+duration*60000<=Date.parse(window[1])) {
          const target=input.readOnly ? host.querySelector('[name=scheduled_at]') : input;
          target.value=dateValue(rounded);
          target.focus();
          if (input.readOnly) status(region,'Compare venues again to use this time.');
        } else status(region,'The meeting duration does not fit in that window.',true);
      }
      return;
    }
    if (action==='pin-origin' || action==='pin-venue') {
      street?.pick(action==='pin-origin'?'origin':'venue');
      return;
    }
    if (action==='street') {
      submit(button,region,openMap);
      return;
    }
    if (action==='replay-route' && journeyDetails?.geometry) {
      const geometry=journeyDetails.geometry, points=geometry.coordinates;
      cancelAnimationFrame(animation);
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
        street.setRoute(geometry);
        return;
      }
      const start=performance.now();
      const frame=now=>{
        const end=Math.min(points.length,Math.max(2,Math.ceil(points.length*(now-start)/1800)));
        street.setRoute({...geometry,coordinates:points.slice(0,end)},false);
        if (end<points.length) animation=requestAnimationFrame(frame);
      };
      animation=requestAnimationFrame(frame);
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
      if (action==='use-saved-place' || action==='delete-saved-place') {
        const index=Number(button.dataset.place), places=readPlaces(), place=places[index];
        if (!place) return;
        if (action==='delete-saved-place') {
          if (place.id) profile=await api('/preferences/places/'+encodeURIComponent(place.id),{},'DELETE');
          else localStorage.setItem('meethalf-places:'+room.self,
            JSON.stringify(localPlaces().filter((_,i)=>i!==place.localIndex)));
          renderPlaces();
          status(region,'Saved place removed.');
        } else {
          [origin.elements.lat.value,origin.elements.lon.value]=place.point;
          origin.elements.mode.value=place.mode;
          origin.elements.limit.value=place.limit ?? '';
          origin.elements.consent.checked=false;
          dirty=true;
          status(region,'Review the coordinates and save your origin for this meeting.');
        }
      }
      if (action==='reverse') {
        const coords=[origin.elements.lat.value,origin.elements.lon.value];
        if (!validPoint(coords)) throw new Error('Place a pin or enter coordinates first.');
        const entry=await api('/geocoding/reverse',coords.map(Number));
        status(region,entry.name || 'No address was found for these coordinates.');
      }
      if (['directions','final-directions','rings','transit','traffic'].includes(action)) {
        const final=action==='final-directions';
        const candidate=final ? room.final : room.results?.candidates.find(venue=>venue.id===chosen);
        if (!candidate || room.closed) return;
        const key=journeyKey, person=own(), url=path+'/journey/'+encodeURIComponent(candidate.id);
        const mode=final ? root.querySelector('#passport-mode').value : person.mode;
        const kind=final ? root.querySelector('#passport-kind').value :
          (action==='transit'||action==='traffic' ? action : person.mode==='metro' ? 'transit' : 'standard');
        let point=person.point;
        if (final) {
          const coords=['#passport-lat','#passport-lon'].map(selector=>root.querySelector(selector).value);
          if (coords.some(Boolean) && !validPoint(coords)) throw new Error('Enter valid latitude and longitude.');
          point=coords.some(Boolean) ? coords.map(Number) : await currentLocation();
        }
        if (!point) throw new Error('Save your starting point first.');
        try { await openMap(); } catch (error) { if (action==='rings') throw error; }
        if (key!==journeyKey) return;
        if (action==='rings') {
          const featureCollection=await api(url+'?rings=true');
          if (key!==journeyKey) return;
          street.setRings?.(featureCollection);
          status(region,'Travel-time rings · 15 min green · 30 min blue · 45 min orange · 60 min purple.');
          return;
        }
        const details=kind==='standard' && street?.getRoute ? await street.getRoute(point,candidate.point,mode) :
          final ? await api(path+'/journey',{point,mode,kind}) : await api(url+'?kind='+kind);
        if (key!==journeyKey) return;
        renderJourney(details);
        status(region,details.geometry && street ? (kind==='transit'?'Metro route is on the map.':'Your route is on the map.') : '');
        root.querySelector('#journey-details').scrollIntoView({block:'nearest'});
      }
      if (action==='forecast') {
        const result=await api(path+'/forecast');
        const output=root.querySelector('#venue-forecast');
        if (!output) return;
        const weather=result.forecast;
        output.textContent=weather ?
          `${dateText(result.when)} · ${weather.temperatureC ?? '—'} °C · ${weather.precipitationPercent ?? '—'}% precipitation chance · ${weather.source}`
          : 'A forecast is unavailable for the next meeting time.';
        if (weather?.precipitationPercent>=50 && room.final.category==='Park') {
          output.append(' Consider a sheltered meeting spot.');
        }
      }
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
      if (action==='close' && confirm(room.final ? 'Cancel this meeting for everyone?' : 'Close this meeting and clear all starting points?')) render(await api(path+'/close',{}));
      if (action==='reopen') {
        const incoming=await api(path+'/reopen',{});
        invitation=incoming.invite;
        try {sessionStorage.setItem('meethalf-invite:'+room.id,invitation);} catch {}
        render(incoming);
        refreshPresence();
      }
      if (action==='repeat') {
        const next=await api(path+'/repeat',{});
        try {sessionStorage.setItem('meethalf-invite:'+next.id,next.invite);} catch {}
        go('/meetings/'+next.id);
      }
      if (action==='share-passport') {
        const text=[room.title,room.final.name,dateText(room.final.nextWhen || room.final.when),
          room.final.cancelled ? 'Cancelled' : ''].filter(Boolean).join(' · ');
        const url=location.origin+'/meetings/'+room.id+'/itinerary';
        if (navigator.share) {
          try {await navigator.share({title:room.title,text,url});}
          catch (error) {if (error.name!=='AbortError') throw error;}
        } else {
          await navigator.clipboard.writeText(text+'\n'+url);
          status(region,'Meeting details copied.');
        }
      }
      if (action==='leave' && confirm('Leave this meeting and remove your starting point?')) {
        await api(path+'/participants/me',{},'DELETE');
        go('/meetings');
      }
      if (action==='remove-member' && confirm('Remove this participant and their starting point?')) {
        await api(path+'/participants/'+encodeURIComponent(button.dataset.member),{},'DELETE');
        await fetchRoom();
      }
    });
  });
}
