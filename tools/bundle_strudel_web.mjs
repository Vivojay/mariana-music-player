// The locked REPL ships a self-registering classic browser script, with its
// matching Web Audio engine embedded. Copy it unchanged for the sandboxed page.
import {copyFile, mkdir, rm} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';

const project = fileURLToPath(new URL('..', import.meta.url));
const source = join(project, 'web', 'strudel-runtime');
const destination = join(project, 'build', 'strudel-runtime');
const require = createRequire(import.meta.url);
const engine = require.resolve('@strudel/repl/dist/index.js');

await mkdir(destination, {recursive:true});
await copyFile(engine, join(destination, 'strudel-repl.js'));
for (const name of ['worklets.js', 'runtime.js', 'index.html']) {
  await copyFile(join(source, name), join(destination, name));
}
// Earlier Vite builds generated these optional sidecars.
for (const name of ['runtime.js.map', 'runtime.css', 'runtime.css.map']) {
  await rm(join(destination, name), {force:true});
}
console.log('Prepared the installed Strudel browser engine in', destination);
