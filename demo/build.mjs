// node demo/build.mjs [FILM_URL] writes the static site to demo/dist.
import {copyFile, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {dirname} from 'node:path';

const here = new URL('.', import.meta.url), root = new URL('../', here), out = new URL('dist/', here);
const pyodide = dirname(createRequire(import.meta.url).resolve('pyodide/package.json')) + '/';
await rm(out, {recursive:true, force:true});
await mkdir(new URL('pyodide/', out), {recursive:true});
await mkdir(new URL('python/', out));
for (const name of ['pyodide.mjs','pyodide.asm.mjs','pyodide.asm.wasm','python_stdlib.zip','pyodide-lock.json']) {
  await copyFile(pyodide + name, new URL('pyodide/' + name, out));
}
for (const name of ['app.py','handoff.py','meko.py','show.py','standin.py','bookings.json','intake.json',
  'scout-answer.json','desk-answer.json','venue.txt']) await copyFile(new URL(name, root), new URL('python/' + name, out));
await copyFile(new URL('demo.py', here), new URL('python/demo.py', out));
for (const name of ['desk.js','style.css']) await copyFile(new URL(name, root), new URL(name, out));
for (const name of ['demo.js','worker.js','_headers']) await copyFile(new URL(name, here), new URL(name, out));

const film = process.argv[2];
if (film) await writeFile(new URL('_redirects', out), '/film.mp4 ' + film + ' 302\n');
const swap = (text, from, to) => {
  if (!text.includes(from)) throw Error('index.html changed: ' + from);
  return text.replace(from, to);
};
let page = await readFile(new URL('index.html', root), 'utf8');
page = swap(page, '<script src="/desk.js">', '<script src="/demo.js"></script><script src="/desk.js">');
page = swap(page, 'Drafts only</span>', 'Drafts only</span>' + (film ? '<a href="' + film + '">Film</a>' : '') +
  '<a href="https://github.com/safzanpirani/house-recall-show">Code</a>');
await writeFile(new URL('index.html', out), page);
