import {cp,mkdir} from 'node:fs/promises';
const copy=(source,target)=>cp(new URL(source,import.meta.url),new URL(target,import.meta.url),{recursive:true});
await mkdir(new URL('./dist/',import.meta.url),{recursive:true});
for(const name of ['index.html','style.css','app.js','sheet.js','plots.js','engine.js','sim-worker.js','utils.js']){
  await copy('./'+name,'./dist/'+name);
}
await copy('../runtime/models','./dist/models');
await copy('../runtime/CircuitBench.ico','./dist/CircuitBench.ico');
await copy('../LICENSE','./dist/LICENSE');
await copy('./NOTICES.md','./dist/NOTICES.md');
for(const name of ['ngspice.js','COPYING','LICENSE']){
  await copy('./node_modules/@o.z/ngspice-wasm/'+name,'./dist/vendor/ngspice/'+name);
}
