import {loadPyodide} from './vendor/pyodide/pyodide.mjs';

const ready = (async () => {
  const get = async path => {
    const response = await fetch(new URL('./core/'+path, import.meta.url));
    if (!response.ok) throw new Error('Could not load '+path);
    return response.text();
  };
  const [python, manifest] = await Promise.all([
    loadPyodide({indexURL: new URL('./vendor/pyodide/', import.meta.url).href}),
    get('modules.json'),
  ]);
  python.FS.mkdir('/circuitbench');
  python.FS.mkdir('/circuitbench/circuitbench');
  await Promise.all([...JSON.parse(manifest).map(name => 'circuitbench/'+name), 'bridge.py'].map(async path =>
    python.FS.writeFile('/circuitbench/'+path, await get(path))));
  python.runPython("import sys\nsys.path.insert(0, '/circuitbench')\nfrom bridge import dispatch");
  return python.globals.get('dispatch');
})();

self.onmessage = async ({data: {id, payload}}) => {
  try {
    const dispatch = await ready;
    self.postMessage({id, value: JSON.parse(dispatch(JSON.stringify(payload)))});
  } catch (error) {
    self.postMessage({id, error: error.message.trim().split('\n').at(-1)});
  }
};
