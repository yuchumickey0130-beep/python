// Exercise study handlers with a synthetic DOM and transport, never real profiles.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const elements=new Map(),requests=[];
const element=id=>({id,value:'',hidden:false,disabled:false,innerHTML:'',closest:()=>({hidden:false})});
for(const id of ['pause-followup','prepare-followup'])elements.set(id,element(id));
const context={console,URLSearchParams,window:{location:{search:''},addEventListener(){}},
 document:{hidden:false,addEventListener(){}},setInterval(){},
 $:id=>elements.get(id)||null,esc:x=>String(x??''),finalSummary:()=>'<p>最終結果</p>',
 auth:{code:'QA',token:'synthetic'},key:'',poll:async()=>{},act:f=>f(),
 api:async(path,data)=>{requests.push({path,data});return {ok:true}}};
vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/followup_ui.js','utf8'),context);
const ui=context.window.followupUI;
function mount(state){
 for(const id of elements.keys())if(!['pause-followup','prepare-followup'].includes(id))elements.delete(id);
 const html=ui.render(state);
 for(const match of html.matchAll(/<(input|select|div|form|button)[^>]*\bid="([^"]+)"[^>]*>/g)){
  const el=element(match[2]);
  if(match[1]==='input')el.value=match[0].match(/value="([^"]*)"/)?.[1]||'';
  if(match[1]==='select'){
   const contents=html.slice(match.index+match[0].length).split('</select>')[0];
   const options=[...contents.matchAll(/<option value="([^"]*)"([^>]*)>/g)];
   el.value=(options.find(o=>o[2].includes('selected'))||options[0])?.[1]||'';
  }
  elements.set(el.id,el);
 }
 ui.bind(state);return html;
}
const settings={goal:'最大罰金',budget:0,target:0,main:{key:'投資履歴',action:'確認のみ',method:'rate',trend:'投資傾向',length:3},secondary:{key:'なし'}};
const state={study_id:'synthetic',phase:'setup_primary',game:1,main_turns:11,condition_name:'通常',condition_table:[],support_settings:settings};
(async()=>{
 const first=mount(state);
 assert(!first.includes('自信がある'));assert(!first.includes('アンケート'));
 assert.equal(elements.get('setup-main-method').value,'累積投資率80％以上／20％以下');
 await elements.get('followup-setup').onsubmit({preventDefault(){}});
 assert.equal(requests[0].path,'/api/followup/setup');
 assert.equal(requests[0].data.answers.settings.budget,0);
 assert.equal(requests[0].data.answers.settings.main.method,'rate');
 assert(!('confidence' in requests[0].data.answers));
 const completed={...state,phase:'followup_games_finished',end_support_messages:[]};
 assert(ui.handles(completed.phase));
 const end=mount(completed);
 assert(end.includes('記録を保存しました'));assert(!end.includes('form'));assert.equal(ui.panel(completed),'');
 assert.equal(elements.get('pause-followup').hidden,true);
 assert(requests.every(r=>!r.path.includes('survey')));
 console.log('Study UI: settings submit correctly, zero budget is valid, and three games finish without a questionnaire.');
})().catch(e=>{console.error(e);process.exitCode=1});
