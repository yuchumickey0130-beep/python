// Common entry never sends an invitation token or exposes model data.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const elements=new Map(),requests=[],storage=new Map();
function element(id){return {id,value:'',checked:false,hidden:false,disabled:false,innerHTML:'',closest:()=>({hidden:false})};}
for(const id of ['code','participant-id','followup-notice','join-form','followup-consent','reenter-followup','prepare-followup'])elements.set(id,element(id));
const context={console,URLSearchParams,window:{location:{search:''},addEventListener(){}},document:{hidden:false,addEventListener(){}},setInterval(){},
 $:id=>elements.get(id)||null,esc:x=>String(x??''),stored:()=>null,showEntry(){},act:f=>f(),poll:async()=>{},
 localStorage:{setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},auth:null,savedAuth:null,authStorageKey:'',key:'',phaseKey:'',state:null,
 api:async(path,data)=>{requests.push({path,data});return path.endsWith('/meta')?{enabled:true,study_id:'synthetic-common'}:{code:'QACODE',token:'synthetic-token',study_id:'synthetic-test'};}};
vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/followup_ui.js','utf8'),context);
(async()=>{
 await context.window.followupUI.configure({});
 assert.equal(context.authStorageKey,'repeat-investment-followup-common');
 assert.equal(elements.get('code').required,true);
 assert(elements.get('participant-id').pattern.includes('{4,32}'));
 elements.get('code').value='D-QA';elements.get('participant-id').value='TESTDATA';elements.get('followup-consent').checked=true;
 await elements.get('join-form').onsubmit({preventDefault(){}});
 await new Promise(setImmediate);
 const start=requests.find(r=>r.path==='/api/protocol/start');
 assert.deepEqual(JSON.parse(JSON.stringify(start.data)),{entry_code:'D-QA',participant_label:'TESTDATA',consent:true});
 assert.equal(context.auth.study_id,'synthetic-test');
 assert.equal(JSON.parse(storage.get('repeat-investment-followup-common')).code,'QACODE');
 console.log('Code entry: researcher code, ID, consent and resume credentials stay in the correct study.');
})().catch(e=>{console.error(e);process.exitCode=1});
