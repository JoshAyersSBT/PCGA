// Execute the actual portal action and ensure HTTP cannot read/send a secret.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(new URL('../portal-v0.20.0.html',import.meta.url),'utf8');
const action=html.split('\n').find(line=>line.startsWith('async function controlAction(name)'));
assert.ok(action);
let warnings=0;
const context={location:{protocol:'http:'},showStatus(){warnings++;},
  document:{getElementById(){throw Error('Read a credential on an insecure origin');}},
  fetch(){throw Error('Transmitted a credential on an insecure origin');}};
vm.createContext(context);vm.runInContext(action,context);
for(const name of ['netbird-configure-api','netbird-connect'])await context.controlAction(name);
assert.equal(warnings,2);
console.log('PASS: HTTP enrollment actions stop before reading or transmitting credentials.');
