import {copyFile, mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';

const root = resolve(import.meta.dirname, '..');
const packageRoot = resolve(root, 'node_modules/maplibre-gl');

export async function copyMap(destination) {
  await mkdir(destination,{recursive:true});
  for (const file of ['maplibre-gl.mjs','maplibre-gl-worker.mjs','maplibre-gl-shared.mjs','maplibre-gl.css']) {
    await copyFile(resolve(packageRoot,'dist',file), resolve(destination,file));
  }
  await copyFile(resolve(packageRoot,'LICENSE.txt'), resolve(destination,'LICENSE.txt'));
}

if (process.argv[1] && resolve(process.argv[1]) === resolve(import.meta.filename)) {
  await copyMap(resolve(root,'web/assets/vendor'));
}
