// A shared study entry code never means stopping other participants' runs.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/index.html','utf8');
const block=source.slice(source.indexOf('function askStop('),source.indexOf('let resetCredentials=null;'));
const elements=new Map(),requests=[];
for(const id of ['stop-description','stop-dialog','cancel-stop','confirm-stop','stop-saved','stop-participant'])elements.set(id,{textContent:'',disabled:false,showModal(){this.open=true},close(){this.open=false}});
let cleared=0;
const context={$:id=>elements.get(id),state:null,auth:null,savedAuth:null,stopAction:null,key:'',act:f=>f(),
 api:async(path,data,token)=>{requests.push({path,data,token})},clearParticipant:()=>{cleared++},poll:async()=>{}};
vm.createContext(context);vm.runInContext(block,context);
(async()=>{
 const credentials={code:'OWN-RUN',entry_code:'S-SHARED',token:'synthetic-token',study_id:'qa'};
 context.savedAuth=credentials;elements.get('stop-saved').onclick();
 assert(elements.get('stop-description').textContent.includes('あなたの今回の実施だけ'));
 assert(elements.get('stop-description').textContent.includes('影響しません'));
 elements.get('cancel-stop').onclick();assert.equal(requests.length,0);
 elements.get('stop-saved').onclick();await elements.get('confirm-stop').onclick();
 assert.equal(requests[0].data.code,'OWN-RUN');assert.equal(requests[0].token,credentials.token);assert.equal(cleared,1);
 context.auth={code:'HUMAN-ROOM',token:'human-token'};context.state={mode:'human'};
 elements.get('stop-participant').onclick();assert(elements.get('stop-description').textContent.includes('参加者全員分'));
 elements.get('cancel-stop').onclick();assert.equal(requests.length,1);
 context.state={mode:'bot'};elements.get('stop-participant').onclick();
 assert(elements.get('stop-description').textContent.includes('あなたの今回の実施だけ'));
 console.log('Stop confirmation distinguishes one-person study runs from shared human rooms; cancel sends nothing.');
})().catch(e=>{console.error(e);process.exitCode=1});
