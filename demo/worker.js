import {loadPyodide} from './pyodide/pyodide.mjs';

const files = ['app.py','handoff.py','meko.py','show.py','standin.py','demo.py',
  'bookings.json','intake.json','scout-answer.json','desk-answer.json','venue.txt'];
const ready = (async () => {
  const [python, ...texts] = await Promise.all([loadPyodide(), ...files.map(async name => {
    const res = await fetch('./python/'+name);
    if (!res.ok) throw Error('Could not load '+name);
    return res.text();
  })]);
  python.FS.mkdir('/house');
  files.forEach((name, i) => python.FS.writeFile('/house/'+name, texts[i]));
  python.runPython('import sys; sys.path.insert(0, "/house")');
  return python.pyimport('demo').answer;
})();

onmessage = async ({data}) => {
  try {
    postMessage({reply: JSON.parse((await ready)(data.path, data.body))});
  } catch (e) {
    postMessage({error: e.message});
  }
};
