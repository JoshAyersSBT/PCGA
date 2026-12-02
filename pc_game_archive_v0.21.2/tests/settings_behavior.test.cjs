const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const context={structuredClone};vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../components/settings-behavior.js'),'utf8'),context);
test('refresh preserves dirty edits and the revision used for conflict detection',()=>{
  const draft=new context.PcgaSettingsDraft({enabled:false,codec:'hevc'},2);
  draft.set('enabled',true);assert.equal(draft.dirty,true);
  draft.refresh({enabled:false,codec:'av1'},3);
  assert.equal(draft.value.enabled,true);assert.equal(draft.value.codec,'hevc');assert.equal(draft.revision,2);
});
test('cancel reloads current saved settings; accept clears dirty state',()=>{
  const draft=new context.PcgaSettingsDraft({enabled:false},2);draft.set('enabled',true);
  draft.cancel({enabled:false},3);assert.equal(draft.dirty,false);assert.equal(draft.revision,3);
  draft.set('enabled',true);draft.accept({enabled:true},4);assert.equal(draft.dirty,false);
});
test('unmodified forms can refresh and state is cloned',()=>{
  const original={enabled:false};const draft=new context.PcgaSettingsDraft(original,1);original.enabled=true;
  assert.equal(draft.value.enabled,false);draft.refresh({enabled:true},2);assert.equal(draft.value.enabled,true);assert.equal(draft.dirty,false);
});
