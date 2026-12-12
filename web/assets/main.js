import { api, esc, heading, icon, root, status, submit } from './common.js';
import { demoPage } from './demo.js';
import {currentLanguage,switchLanguage,t} from './i18n.js';
import { roomPage, roomsPage, createPage, joinPage, createForm, wireCreateForm, wireInviteForm } from './rooms.js';

const theme = document.querySelector('#theme');
try { document.documentElement.dataset.theme = localStorage.getItem('meethalf-theme') || 'light'; } catch {}
theme.addEventListener('click', () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('meethalf-theme',next); } catch {}
});

function home() {
  root.innerHTML = `<section class="wrap hero">
    <div class="hero-copy"><p class="eyebrow"><i class="signal"></i> ${t('Travel-time meeting planner')}</p>
      <h1>${t('Different places.')}<br><em>${t('One perfect meeting.')}</em></h1>
      <p>${t('Pick a place to meet together. Share a private room, compare the journeys, and agree on a venue and time.')}</p>
      <div class="trust">${icon('lock',16)} ${t('Your starting point stays private.')}</div>
    </div><div class="panel home-planner"><h2>${t('Plan a meeting')}</h2>${createForm()}
      <details class="room-settings"><summary>${t('Join with an invitation')}</summary>
        <form class="form" id="invite-open" method="post">
          <label>${t('Meeting invitation')}<input name="invite" autocomplete="off" placeholder="${t('Paste the invitation link')}" required maxlength="250"></label>
          <button class="button outline">${t('Open invitation')}</button>
          <p class="status" id="invite-status" role="status"></p>
        </form>
      </details>
    </div>
    </section>
    <section class="workflow" aria-label="How MeetHalf works"><div class="wrap workflow-inner">
      <div class="step"><div class="step-icon">${icon('pinpoint')}</div><div><h2>${t('Share your starting point')}</h2><p>${t('Invite your group and pick how you’ll travel.')}</p></div></div>
      <div class="step"><div class="step-icon">${icon('routes')}</div><div><h2>${t('Compare the journeys')}</h2><p>${t('See who travels how far and what each venue costs in time.')}</p></div></div>
      <div class="step"><div class="step-icon">${icon('ballot')}</div><div><h2>${t('Decide together')}</h2><p>${t('Vote on a venue and send everyone the plan.')}</p></div></div>
    </div></section>`;
  wireCreateForm();
  wireInviteForm();
}

async function login() {
  document.title = 'Sign in · MeetHalf';
  const error = new URLSearchParams(location.search).get('error');
  root.innerHTML = `<div class="wrap article">${heading('Sign in to MeetHalf','Open your meetings from any device.')}
    <div class="auth-card">
      <a class="button outline" id="google-login" href="/api/v1/auth/google" hidden>${t('Continue with Google')} ${icon('up',15)}</a>
      <form class="form" id="email-form" method="post" hidden><label>${t('Email address')}<input name="email" type="email" autocomplete="email" required maxlength="254"></label>
      <button class="button primary">${t('Email me a six-digit code')}</button></form>
      <form class="form" id="code-form" method="post" hidden><label>${t('Six-digit code')}<input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required></label>
      <button class="button primary">${t('Verify and sign in')}</button><button type="button" class="button outline small" id="resend">${t('Resend code')}</button></form>
      <p class="status" id="login-status" role="status">${error==='google-unconfigured'?'Google sign-in has not been configured on this instance.':error?'Google sign-in could not be completed.':''}</p>
      <hr><a class="button outline" href="/meetings/new">${t('Continue as guest')}</a></div></div>`;
  const emailForm = root.querySelector('#email-form');
  const codeForm = root.querySelector('#code-form');
  codeForm.style.display='none';
  const region = root.querySelector('#login-status');
  const resend = root.querySelector('#resend');
  api('/providers/status').then(providers=>{
    root.querySelector('#google-login').hidden=!providers.google;
    emailForm.hidden=!providers.email;
    if (!providers.google && !providers.email)
      status(region,'Account sign-in is not enabled here. Continue as a guest to plan a meeting.');
  }).catch(()=>status(region,'Could not check sign-in options. Continue as a guest or try again.',true));
  let email;
  function cooldown() {
    let remaining=60;
    const tick=()=> { resend.disabled=remaining>0; resend.textContent=remaining>0?`Resend in ${remaining--}s`:'Resend code'; };
    tick();
    const interval=setInterval(()=>{tick();if(!resend.disabled)clearInterval(interval);},1000);
  }
  emailForm.addEventListener('submit',event => {
    event.preventDefault();
    submit(emailForm.querySelector('button'),region,async()=>{
      email = new FormData(emailForm).get('email');
      const result=await api('/auth/otp',{email});
      status(region,result.message);
      emailForm.style.display='none';
      codeForm.hidden=false;
      codeForm.style.display='';
      codeForm.elements.code.focus();
      cooldown();
    });
  });
  codeForm.addEventListener('submit',event=>{
    event.preventDefault();
    submit(codeForm.querySelector('button'),region,async()=>{
      await api('/auth/verify',{email,code:new FormData(codeForm).get('code')});location.assign('/meetings');
    });
  });
  resend.addEventListener('click',async()=> {
    resend.disabled=true;
    try { status(region,(await api('/auth/otp',{email})).message); cooldown(); }
    catch (error) { status(region,error.message,true); resend.disabled=false; }
  });
}

const articles = {
  '/how-it-works':['How it works',`<ol><li>Create a meeting and share its invitation with the group.</li><li>Everyone submits a private origin, travel mode, and optional travel time limit.</li><li>Share availability, compare feasible venues, vote, and download the finalized calendar event.</li></ol><a class="button primary" href="/meetings/new">${t('Create a meeting')}</a>`],
  '/features':['The Meeting Atlas',`<p>Compare approaches and trip times, trace the recommendation pipeline, and use room voting to make a shared choice.</p><a class="button primary" href="/demo">Open the Atlas</a>`],
  '/methodology':['FairMeet methodology',`<p>FairMeet builds a travel-time matrix between participants and candidate venues. Unreachable trips or trips over a participant’s limit eliminate a candidate.</p><h2>Ranking</h2><p>Rank feasible venues by normalized longest trip, total trip time and travel-time spread. A smaller weighted score ranks higher. The Pareto indicator identifies venues no other feasible option improves across all three metrics.</p><h2>Data sources</h2><p>The demo uses a synthetic street network and mode-specific speeds. A configured live instance can use Valhalla. Without it, meeting rooms show labeled straight-line estimates.</p><a class="button primary" href="/lab">Open the Algorithm Lab</a>`],
  '/privacy':['Privacy',`<p>When you select <strong>${t('Use my location')}</strong>, your browser asks for permission. You can enter coordinates manually. Sharing your starting point with MeetHalf requires a separate consent checkbox.</p><h2>Who can see your origin?</h2><p>Your exact starting point is available only to you in the room. Other participants see readiness, recent presence, trip estimates and any group transport estimate. Routing services receive coordinates to calculate trips. In-app calendar exports and invitation links exclude starting points.</p><h2>Availability and saved places</h2><p>See your own availability and the group overlap. You can clear your availability before finalizing. Places you save to your profile remain private and can be deleted from Your meetings. Guest places are tied to the guest session.</p><h2>Street map and weather</h2><p>Live rooms request street map tiles for the visible area. Checking the weather sends the venue area and meeting hour to the forecast provider.</p><h2>Retention</h2><p>Finalizing or closing clears exact room origins and availability. Open rooms expire after 24 hours. Newly finalized itineraries remain available for 30 days after the last scheduled meeting.</p>`],
  '/terms':['Using MeetHalf',`<p>Use the app to coordinate with people who agree to join your meeting. Check route estimates, venue availability, accessibility, and opening hours independently before travel.</p>`],
  '/about':['About MeetHalf',`<p>MeetHalf is a meeting-planning application by Tarun Jangid. It compares group travel and helps participants make a shared decision.</p><a class="text-link" href="/methodology">Read the methodology ${icon('up',15)}</a>`],
  '/docs':['Developer documentation',`<p>Use the versioned REST API to create collaborative rooms, submit participant locations, rank venue candidates, and export an itinerary.</p><a class="button outline" href="/api/docs">Open API reference ${icon('up',15)}</a>`],
};
async function benchmarks() {
  root.innerHTML=`<article class="wrap article">${heading('Benchmarks','Measured locally with a deterministic graph fixture.')}<p role="status" id="bench-status">Loading measured results…</p><div id="benchmark-table" class="grid-scroll"></div></article>`;
  try {
    const response=await fetch('/assets/benchmarks.json');
    if (!response.ok) throw new Error('Run the repository benchmark script to generate local results.');
    const info=await response.json();
    status(root.querySelector('#bench-status'),`${info.runs} runs per participant count. Python ${info.python} · ${info.system}. Timings exclude HTTP and live providers.`);
    root.querySelector('#benchmark-table').innerHTML=`<table class="matrix"><thead><tr><th>${t('Participants')}</th><th>Median</th><th>P95</th><th>Candidate count</th></tr></thead><tbody>
    ${info.scaling.map(row=>`<tr><th>${row.participants}</th><td>${row.p50_ms.toFixed(2)} ms</td><td>${row.p95_ms.toFixed(2)} ms</td><td>${row.candidates}</td></tr>`).join('')}</tbody></table>`;
  } catch (error) { status(root.querySelector('#bench-status'),error.message,true); }
}

async function accountPrivacy() {
  root.innerHTML=`<article class="wrap article">${heading('Account privacy','Delete your account and associated meeting data.')}
    <p>Deletion closes rooms you host, removes you from other rooms, and signs you out of all sessions.</p>
    <button type="button" class="button outline" id="delete-account" hidden>Delete account</button>
    <p class="status" role="status"></p></article>`;
  const button=root.querySelector('#delete-account'), region=root.querySelector('.status');
  try {
    const user=await api('/auth/me');
    button.hidden=!user.signedIn;
    if (!user.signedIn) status(region,'Sign in to manage your account.');
  } catch (error) {status(region,error.message,true);}
  button.addEventListener('click',()=>{
    if (!confirm('Permanently delete your MeetHalf account and hosted meetings?')) return;
    submit(button,region,async()=>{await api('/auth/delete-account',{});location.assign('/');});
  });
}

document.documentElement.lang=currentLanguage();
for (const element of document.querySelectorAll('[data-i18n]')) element.textContent=t(element.dataset.i18n);
const languageChoice=document.querySelector('#language-choice');
languageChoice.value=currentLanguage();
languageChoice.addEventListener('change',()=>switchLanguage(languageChoice.value));
const path=location.pathname.replace(/\/$/,'') || '/';
if (path==='/') home();
else if (path==='/demo' || path==='/lab') demoPage(path==='/lab');
else if (path==='/login' || path==='/verify') login();
else if (path==='/meetings' || path==='/dashboard') roomsPage();
else if (path==='/meetings/new') createPage();
else if (path.startsWith('/join/')) joinPage(path.split('/')[2]);
else if (path.startsWith('/meetings/')) roomPage(path.split('/')[2], path.split('/')[3]);
else if (path==='/benchmarks') benchmarks();
else if (path==='/settings/privacy') accountPrivacy();
else if (articles[path]) {
  const [title,body]=articles[path];
  document.title=title+' · MeetHalf';
  root.innerHTML=`<article class="wrap article">${heading(title)}${body}</article>`;
} else {
  root.innerHTML=`<article class="wrap article">${heading('Page not found','Return to MeetHalf to find your meeting.')}<a class="button primary" href="/">Go home</a></article>`;
}
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
const installButton=document.querySelector('#install-app');
let pendingInstall;
addEventListener('beforeinstallprompt',event=>{
  event.preventDefault();
  pendingInstall=event;
  installButton.hidden=false;
});
installButton.addEventListener('click',async()=>{
  const prompt=pendingInstall;
  pendingInstall=null;
  installButton.hidden=true;
  if (prompt) await prompt.prompt().catch(()=>{});
});
addEventListener('appinstalled',()=>{installButton.hidden=true; pendingInstall=null;});
