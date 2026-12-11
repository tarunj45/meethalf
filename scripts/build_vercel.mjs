import {cp, mkdir, writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {copyMap} from './build_map.mjs';

const project = resolve(import.meta.dirname,'..');
const remote = new URL(process.env.MEETHALF_BACKEND_ORIGIN || 'https://missing.invalid');
if (remote.hostname === 'missing.invalid' || remote.protocol !== 'https:' || remote.pathname !== '/'
    || remote.search || remote.hash || remote.username || remote.password) {
  throw new Error('Set MEETHALF_BACKEND_ORIGIN to the HTTPS origin of your FastAPI deployment.');
}
const out = resolve(project,'.vercel/output');
const staticRoot = resolve(out,'static');
await mkdir(out,{recursive:true});
await cp(resolve(project,'web'),staticRoot,{recursive:true});
await copyMap(resolve(staticRoot,'assets/vendor'));
await writeFile(resolve(staticRoot,'assets/hosting.js'),`export const backendOrigin = ${JSON.stringify(remote.origin)};\n`);
const headers = {
  'Referrer-Policy':'no-referrer',
  'X-Content-Type-Options':'nosniff',
  'Permissions-Policy':'geolocation=(self), microphone=(), camera=()',
  'Content-Security-Policy':`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tiles.openfreemap.org; connect-src 'self' https://tiles.openfreemap.org wss://${remote.host}; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'`
};
const routes = [
  {src:'^/api/(.*)$',dest:`${remote.origin}/api/$1`},
  {src:'^/(health|ready)$',dest:`${remote.origin}/$1`},
  {src:'^/(join|meetings)(?:/.*)?$',headers:{'Cache-Control':'no-store'},continue:true},
  {src:'^/.*$',headers,continue:true},
  {src:'^/offline/?$',dest:'/offline.html'},
  {handle:'filesystem'},
  {src:'^/(?:|demo|lab|methodology|how-it-works|features|about|privacy|terms|docs|login|verify|benchmarks|dashboard|settings/privacy)/?$',dest:'/index.html'},
  {src:'^/(?:join|meetings)(?:/[^/]+(?:/(?:compare|itinerary))?)?/?$',dest:'/index.html'},
  {src:'^/.*$',dest:'/index.html',status:404}
];
await writeFile(resolve(out,'config.json'),JSON.stringify({version:3,routes},null,2));
console.log('Built .vercel/output with the web app and FastAPI rewrites.');
