import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {readFile} from 'node:fs/promises';
import {simulate} from './dist/engine.js';

const origin = 'http://127.0.0.1:8766';
const server = spawn(process.env.CB_PYTHON || 'python',
  ['-m','flask','--app','app','run','--port','8766'], {stdio:'inherit'});
try {
  let page;
  for (let attempt=0; attempt<40; attempt++) {
    try { page = await fetch(origin); break; }
    catch { await delay(100); }
  }
  assert.ok(page?.ok,'Flask did not serve the frontend');
  const html=await page.text();
  assert.match(html, /Vercel edition/);
  assert.doesNotMatch(html,/vendor\/pyodide/);
  assert.ok((await fetch(origin+'/app.js')).ok);
  async function call(op, data={}) {
    const response = await fetch(origin+'/api/engine',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({op,...data}),
    });
    const result=await response.json();
    if(!response.ok)throw new Error(result.error);
    return result;
  }
  async function voltage(project, name, draft) {
    const deck=await call(draft?'edited_netlist':'netlist',{project,deck:draft});
    const results=await simulate(deck.input);
    assert.ok(!results.error,results.log);
    const wave=await call('waveform',{raw:results.raw});
    const index=wave.names.indexOf(name);
    assert.ok(index>=0);
    return wave.rows[0][index][0];
  }
  const {project}=await call('init');
  assert.equal(await voltage(project,'v(out)'),5);
  const {deck}=await call('netlist',{project});
  assert.equal(await voltage(project,'v(out)',deck.replace('R2 out 0 1k','R2 out 0 3k')),7.5);
  assert.equal(await voltage(project,'v(out)'),5);
  const amplifier=JSON.parse(await readFile(new URL('../examples/cmos-opamp/CMOS op-amp follower.cwb',import.meta.url),'utf8'));
  amplifier.active='Operating point';
  assert.ok(Math.abs(await voltage(amplifier,'v(out)')-2.501207)<0.0001);
  await assert.rejects(()=>call('invalid'),/Unsupported/);
  console.log('Flask frontend, CB-Engine API, divider, edited deck and CMOS CWB verified.');
} finally {
  if(server.exitCode===null){
    const closed=once(server,'exit');
    server.kill();
    await closed;
  }
}
