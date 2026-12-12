import {currentLanguage,t} from './i18n.js';
export const root = document.querySelector('#main');
export const modes = {drive: 'Drive', cycle: 'Cycle', walk: 'Walk'};
export const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const time = n => Math.round(n) + ' min';
export const heading = (title, description = '') => `<div class="page-heading"><h1>${t(title)}</h1>${description ? `<p>${t(description)}</p>` : ''}</div>`;
export function modeOptions(current = 'drive', includeMetro=false) {
  const choices=includeMetro ? {...modes,metro:'Metro'} : modes;
  return Object.entries(choices).map(([value, label]) => `<option value="${value}" ${value === current ? 'selected' : ''}>${t(label)}</option>`).join('');
}
export async function api(path, data, method = data ? 'POST' : 'GET') {
  const options = {method, credentials:'same-origin'};
  if (data) {
    options.headers = {'Content-Type':'application/json'};
    options.body = JSON.stringify(data);
  }
  const response = await fetch('/api/v1'+path, options);
  const body = response.headers.get('content-type')?.includes('application/json') ? await response.json() : null;
  if (!response.ok) {
    const error = new Error(typeof body?.detail === 'string' ? body.detail : 'MeetHalf could not complete the request. Try again in a moment.');
    error.status = response.status;
    throw error;
  }
  if (body === null) throw new Error('MeetHalf returned an unexpected response. Try again in a moment.');
  return body;
}
export function status(element, message, error = false) {
  element.textContent = t(message);
  element.classList.toggle('error', error);
}
export async function submit(button, region, work) {
  if (button.disabled) return;
  button.disabled = true;
  status(region, '');
  try { await work(); }
  catch (error) { status(region, error.message, true); }
  finally { button.disabled = false; }
}
export const presets = `<option value="balanced">${t('Balanced')}</option><option value="fair">${t('Smallest time difference')}</option><option value="max">${t('Shortest longest trip')}</option><option value="total">${t('Lowest total travel')}</option>`;
export const locationText = point => point ? point.map(n => Number(n).toFixed(4)).join(', ') : '';
let dateLocale;
try { dateLocale=localStorage.getItem('meethalf-date-locale')==='hi' ? 'hi-IN' : undefined; } catch {}
export function preferDateLocale(locale) {
  dateLocale=locale==='hi' ? 'hi-IN' : undefined;
  try { localStorage.setItem('meethalf-date-locale',locale); } catch {}
}
export const dateText = value => new Date(value).toLocaleString(currentLanguage()==='hi' ? 'hi-IN' : dateLocale, {dateStyle:'medium', timeStyle:'short'});
export function icon(name, size = 20) {
  const items = {
    pinpoint:'<path d="M20 10c0 5-8 11-8 11s-8-6-8-11a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.6"/>',
    routes:'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h6a4 4 0 0 1 0 8H9a3 3 0 0 0 0 6h8"/>',
    ballot:'<path d="M4 11 6 7m12 0 2 4M3 11h18v9H3zM9 7l3 3 5-6"/>',
    compass:'<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    lock:'<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v2"/>',
    play:'<path d="M9 5l11 7-11 7z"/>',
    left:'<path d="M19 12H5m7 7-7-7 7-7"/>',
    up:'<path d="M5 19 19 5M8 5h11v11"/>',
    arrow:'<path d="M4 12h15m-6-6 6 6-6 6"/>',
    group:'<circle cx="9" cy="8" r="3"/><path d="M3 19v-1a6 6 0 0 1 12 0v1m6 0v-1a5 5 0 0 0-4-5m0-8a3 3 0 0 1 0 6"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6h4"/>'
  };
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${items[name] || ''}</svg>`;
}
