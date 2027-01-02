const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/index.html','utf8');
const block=source.slice(source.indexOf('let resetCredentials=null;'),source.indexOf("$('resume').onclick="));
const elements=new Map(),requests=[],saved=new Map();
for(const id of ['reset-saved-test','reset-test','cancel-test-reset','confirm-test-reset','test-reset-dialog'])elements.set(id,{disabled:false,showModal(){this.open=true},close(){this.open=false}});
const old={code:'OLD',token:'old-synthetic-token',study_id:'synthetic',entry_code:'S-TEST',is_test:true};
const context={$:id=>elements.get(id),auth:{...old},savedAuth:{...old},state:{is_test:true},authStorageKey:'synthetic-key',renderRevision:0,key:'old',phaseKey:'old',act:f=>f(),poll:async()=>{},
 localStorage:{setItem:(k,v)=>saved.set(k,v)},acceptState:s=>{context.accepted=s},
 api:async(path,data,token)=>{requests.push({path,data,token});return {code:'NEW',token:'new-synthetic-token',study_id:'synthetic',entry_code:'S-TEST',is_test:true,state:{phase:'setup_primary',is_test:true}}}};
vm.createContext(context);vm.runInContext(block,context);
(async()=>{
 context.state.is_test=false;elements.get('reset-test').onclick();assert(!elements.get('test-reset-dialog').open);assert.equal(requests.length,0);
 context.state.is_test=true;elements.get('reset-test').onclick();assert(elements.get('test-reset-dialog').open);
 elements.get('cancel-test-reset').onclick();assert(!elements.get('test-reset-dialog').open);assert.equal(requests.length,0);
 elements.get('reset-saved-test').onclick();await elements.get('confirm-test-reset').onclick();
 assert.equal(requests.length,1);assert.equal(requests[0].path,'/api/followup/test-reset');assert.equal(requests[0].data.code,'OLD');assert.equal(requests[0].token,old.token);
 assert.equal(context.auth.code,'NEW');assert.equal(context.auth.token,'new-synthetic-token');assert.equal(context.auth.entry_code,'S-TEST');
 assert.equal(JSON.parse(saved.get('synthetic-key')).code,'NEW');assert.equal(context.accepted.phase,'setup_primary');assert(!elements.get('test-reset-dialog').open);assert.equal(elements.get('confirm-test-reset').disabled,false);
 console.log('Synthetic reset: cancel preserves run; confirmation replaces saved credentials and displays fresh setup.');
})().catch(e=>{console.error(e);process.exitCode=1});
