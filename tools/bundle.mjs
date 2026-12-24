// Builds viewer.min.js from engine.js. With --check it only compares, so that everyone can see that the
// bundled file contains these versions of three.js, cannon-es and fflate and nothing else.
import { build } from 'esbuild';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const folder = new URL('../skills/open3dbuilds/assets/viewer/', import.meta.url);
const target = new URL('viewer.min.js', folder);
const result = await build({
  entryPoints: [fileURLToPath(new URL('engine.js', folder))],
  nodePaths: [fileURLToPath(new URL('node_modules', import.meta.url))],
  bundle: true,
  minify: true,
  format: 'iife',
  globalName: 'Engine',
  write: false,
});
const fresh = Buffer.from(result.outputFiles[0].contents);
if (!process.argv.includes('--check')) {
  await writeFile(target, fresh);
  console.log(`viewer.min.js written, ${fresh.length} bytes`);
} else if (fresh.equals(await readFile(target))) {
  console.log('viewer.min.js matches its sources');
} else {
  console.error('viewer.min.js does not match engine.js and the versions in package.json');
  process.exitCode = 1;
}
