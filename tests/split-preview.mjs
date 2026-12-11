// Loopback-only emulator for the Vercel static files and /api external rewrite.
import {createServer, request} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve, extname, sep} from 'node:path';

const backend = new URL('http://127.0.0.1:8791');
const assets = resolve(import.meta.dirname,'../.vercel/output/static');
const types = {'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript',
  '.svg':'image/svg+xml','.css':'text/css','.png':'image/png','.webmanifest':'application/manifest+json',
  '.json':'application/json'};
createServer(async (incoming,outgoing) => {
  const url = new URL(incoming.url,'http://localhost:8790');
  if (url.pathname.startsWith('/api/') || ['/ready','/health'].includes(url.pathname)) {
    const upstream=request(new URL(url.pathname+url.search,backend),{
      method:incoming.method,headers:{...incoming.headers,host:backend.host}
    },response=>{
      outgoing.writeHead(response.statusCode,response.headers);
      response.pipe(outgoing);
    });
    upstream.on('error',()=>{outgoing.writeHead(502);outgoing.end();});
    incoming.pipe(upstream);
    return;
  }
  if (url.pathname === '/assets/hosting.js') {
    outgoing.writeHead(200,{'Content-Type':'text/javascript'});
    outgoing.end(`export const backendOrigin = ${JSON.stringify(backend.origin)};\n`);
    return;
  }
  const pagePath=url.pathname==='/offline' ? '/offline.html' : url.pathname;
  const file=resolve(assets,'.'+decodeURIComponent(pagePath));
  if (file !== assets && !file.startsWith(assets+sep)) { outgoing.writeHead(403);outgoing.end();return; }
  const type=types[extname(file)];
  const path=type ? file : resolve(assets,'index.html');
  try {
    const body=await readFile(path);
    outgoing.writeHead(200,{'Content-Type':type || 'text/html'});
    outgoing.end(body);
  } catch {
    outgoing.writeHead(404);
    outgoing.end();
  }
}).listen(8790,'127.0.0.1');
