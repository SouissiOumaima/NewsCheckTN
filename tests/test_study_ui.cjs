'use strict';
const assert = require('node:assert/strict');
const {validatePayload,observation,csv} = require('../evaluation/study_ui/app.js');
const row={participant_id:'p01',case_id:'fake',order:1,condition:'manual',text:'Cas fictif'};
const payload={schema_version:1,participant_id:'p01',cases:[row]};
assert.equal(validatePayload(payload),payload);
assert.throws(()=>validatePayload({...payload,cases:[{...row,reference:'FAUX'}]}));
assert.throws(()=>validatePayload({...payload,cases:[row,row]}));
assert.throws(()=>validatePayload({...payload,cases:[{...row,participant_id:'p02'}]}));
assert.throws(()=>observation(row,0,'VRAI','completed',''));
assert.throws(()=>observation(row,12,'','completed',''));
assert.throws(()=>observation(row,12,'FAUX','not_completed',''));
const missing=observation(row,245,'','not_completed','Incident humain');
assert.equal(missing.prediction,'');
assert.equal(missing.seconds,'245.000');
assert.match(csv([missing]),/not_completed/);
assert.match(csv([observation(row,1.5,'FAUX','completed','Virgule, et "guillemets"')]),/"Virgule, et ""guillemets"""/);
assert.throws(()=>validatePayload({...payload,reference:'VRAI'}));
assert.match(csv([observation(row,1,'FAUX','completed','=2+2')]),/'=2\+2/);

// Simulation unitaire du DOM, sans navigateur, réseau, participant ou chronométrage réel.
const fs = require('node:fs');
const vm = require('node:vm');
const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id,{hidden:false,disabled:false,value:'',checked:false,textContent:'',handlers:{},addEventListener(name,fn){this.handlers[name]=fn;}});
  return elements.get(id);
};
let fakeNow=1000, savedBlob;
const sandbox={module:{exports:{}},document:{getElementById:element,createElement(){return {click(){}};}},
  performance:{now:()=>fakeNow},window:{addEventListener(){}},navigator:{clipboard:{writeText:async()=>{}}},
  Blob, URL:{createObjectURL(blob){savedBlob=blob;return 'unit-test-only';},revokeObjectURL(){}},
  setInterval(){},setTimeout(){},confirm:()=>true};
vm.runInNewContext(fs.readFileSync(require.resolve('../evaluation/study_ui/app.js'),'utf8'),sandbox);
(async()=>{
  const second={...row,case_id:'fake2',order:2,condition:'assisted',text:'Autre cas fictif'};
  await element('load').handlers.change({target:{files:[{text:async()=>JSON.stringify({...payload,cases:[row,second]})}]}});
  element('consent').checked=true;element('consent').handlers.change();
  assert.equal(element('task').hidden,false);
  assert.equal(element('claim').textContent.includes('Cas fictif'),false);
  element('start').handlers.click();
  assert.equal(element('claim').textContent,'Cas fictif');
  assert.equal(element('open').hidden,true);
  fakeNow+=6000;element('prediction').value='VRAI';element('finish').handlers.click();
  assert.equal(element('claim').textContent.includes('Autre cas'),false);
  element('start').handlers.click();assert.equal(element('open').hidden,false);
  fakeNow+=2000;element('unfinished').handlers.click();
  assert.equal(element('done').hidden,false);
  element('export').handlers.click();
  const exported=await savedBlob.text();
  assert.match(exported,/"6.000","VRAI","completed"/);
  assert.match(exported,/"2.000","","not_completed"/);
  assert.equal(exported.includes('Cas fictif'),false);
  console.log('Contrôles UI et parcours DOM simulé réussis (données fictives).');
})().catch(e=>{console.error(e);process.exitCode=1;});
