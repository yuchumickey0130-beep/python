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
 const html=ui.render(state)+ui.panel(state);
 for(const match of html.matchAll(/<(input|select|div|form|button|span|p)[^>]*\bid="([^"]+)"[^>]*>/g)){
  const el=element(match[2]);
  el.disabled=/\sdisabled(?:\s|>)/.test(match[0]);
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
 const setup=requests.find(r=>r.path==='/api/followup/setup');
 assert.equal(setup.data.answers.settings.budget,0);
 assert.equal(setup.data.answers.settings.main.method,'rate');
 assert(!('confidence' in setup.data.answers));
 const completed={...state,phase:'followup_games_finished',end_support_messages:[]};
 assert(ui.handles(completed.phase));
 const end=mount(completed);
 assert(end.includes('記録を保存しました'));assert(!end.includes('form'));assert.equal(ui.panel(completed),'');
 assert.equal(elements.get('pause-followup').hidden,true);
 assert(requests.every(r=>!r.path.includes('survey')));
 const revised={...state,support_revision:'support-abc-common-12turns-20261231',main_turns:12,support_intro:{},support_settings:{...settings,secondary:{key:'直前人数',threshold:4,operator:'以上',action:'確認のみ'}}};
 const revisedStart=mount(revised);
 assert(revisedStart.includes('12ターン×３ゲーム'));assert(revisedStart.includes('次へ：副基準を選ぶ'));
 const recommendation=mount({...revised,phase:'setup_profile',secondary_recommendation:{factor:'N'},trait_candidates:[]});
 assert(recommendation.includes('おすすめ（変更可）'));assert(!recommendation.includes('ご自身の感覚に近い'));
 assert.equal(elements.get('profile-secondary-key').value,'直前人数');
 await elements.get('followup-profile').onsubmit({preventDefault(){}});
 const profileRequest=requests.findLast(r=>r.path==='/api/followup/setup'&&r.data.step==='profile');
 assert.equal(profileRequest.data.answers.secondary.key,'直前人数');assert(!('traits' in profileRequest.data.answers));
 const modelAdvice=ui.advice({...revised,support_messages:[{id:'MODEL_UP',group:'model',text:'共通文言'},{id:'MODEL_LOW',group:'model',text:'別の共通文言'}],support_headings:{model:'💡 過去の選び方からの参考情報'}});
 assert.equal((modelAdvice.match(/<h4/g)||[]).length,1);assert(modelAdvice.includes('💡 過去の選び方からの参考情報'));
 assert(ui.panel({...revised,phase:'game_summary',criteria_editable:true,goal_editable:true}).includes('criteria-form'));
 const active={...revised,phase:'decision',criteria_editable:false,goal_editable:true};
 const live=mount(active);
 assert(live.includes('id="goal-form"'));assert(!live.includes('id="criteria-form"'));assert(live.includes('このゲーム中は変更できません'));
 elements.get('goal-edit-goal').value='１位';elements.get('goal-edit-goal').onchange();
 await elements.get('goal-form').onsubmit({preventDefault(){}});
 const goalRequest=requests.findLast(r=>r.path==='/api/followup/goal');
 assert.equal(goalRequest.data.goal.goal,'１位');assert(!('main' in goalRequest.data.goal));
 const boundary=mount({...active,phase:'practice_finished',criteria_editable:true});
 assert(boundary.includes('練習の前後・ゲーム間のみ'));assert(!boundary.includes('基準値'));assert(!boundary.includes('>比較<'));
 elements.get('edit-main-key').value='公開順位';elements.get('edit-main-key').onchange();
 elements.get('edit-main-threshold').value='5';elements.get('edit-main-operator').value='以上';
 assert.equal(elements.get('edit-main-lead').textContent,'公開時点の順位が');
 assert.equal(elements.get('edit-main-unit').textContent,'位');
 assert(elements.get('edit-main-operator').innerHTML.includes('value="以上" selected>以下（下位側）'));
 await elements.get('criteria-form').onsubmit({preventDefault(){}});
 const criteriaRequest=requests.findLast(r=>r.path==='/api/followup/settings');
 assert.equal(criteriaRequest.data.settings.main.threshold,5);assert.equal(criteriaRequest.data.settings.main.operator,'以上');
 elements.get('edit-main-key').value='投資履歴';elements.get('edit-main-key').onchange();
 elements.get('edit-main-method').value='直近の連続回数';elements.get('edit-main-method').onchange();
 assert(elements.get('edit-main-trend').innerHTML.includes('すべて非投資'));
 elements.get('edit-main-method').value='累積投資率80％以上／20％以下';elements.get('edit-main-method').onchange();
 assert(elements.get('edit-main-length-row').hidden);assert(elements.get('edit-main-trend').innerHTML.includes('20％以下'));
 const resultEditor=mount({...active,phase:'result'});assert(!resultEditor.includes('id="criteria-form"'));assert(resultEditor.includes('id="goal-form"'));
 assert(ui.render({...revised,phase:'game_summary',end_support_messages:[{id:'BUDGET_FINAL_OK',group:'goal',text:'確定した予算結果'}]}).includes('確定した予算結果'));
 const noFine=mount({...state,fine_enabled:false});
 assert(noFine.includes('今回は罰金なし'));
 assert(!noFine.includes('value="最大罰金"'));
 const wait=mount({...state,phase:'break',durations:{rest:120},external_surveys:{enabled:true,post_game_confirmed:false,post_game_url:null,test_bypass:false}});
 assert(wait.includes('フォーム準備中'));assert(!wait.includes('id="ready"'));assert(!wait.includes('id="survey-confirm"'));
 const demo=mount({...state,phase:'break',durations:{rest:2},external_surveys:{enabled:true,post_game_confirmed:false,post_game_url:null,test_bypass:true}});
 assert(demo.includes('TEST用：アンケートを省略'));
 const last=mount({...completed,external_surveys:{enabled:true,post_game_confirmed:true,final_confirmed:false,final_url:null,test_bypass:false}});
 assert(last.includes('最終比較アンケート'));assert(!last.includes('この画面は閉じて構いません'));
 const finalDone=mount({...completed,external_surveys:{enabled:true,post_game_confirmed:true,final_confirmed:true}});
 assert(finalDone.includes('この画面は閉じて構いません'));
 const collection={...state,phase:'collection_setup',study_kind:'collection',decision_progression:'single',main_turns:16,fine_enabled:false,durations:{decision:30,result:30,rest:120}};
 const summary=mount({...collection,phase:'game_summary',manual_game_summary:true});
 assert(summary.includes('id="summary-next"'));assert(!summary.includes('確認時間'));
 await elements.get('summary-next').onclick();
 assert(requests.some(r=>r.path==='/api/game-summary/next'&&r.data.game===1));
 const selfPaced=mount({...collection,phase:'break',manual_game_summary:true});
 assert(selfPaced.includes('ゲーム2を始める'));assert(!selfPaced.includes('最低'));assert(!selfPaced.includes('最終結果'));
 await elements.get('ready').onclick();
 const migrated=mount({...collection,game:2,manual_game_summary:true});
 assert(migrated.includes('ゲーム2を始める'));assert(!migrated.includes('ルール'));assert(!migrated.includes('checkbox'));
 await elements.get('continue-game').onclick();
 const baseline=mount(collection);
 const startCount=requests.filter(r=>r.path==='/api/followup/begin').length;
 const practice=mount({...collection,phase:'practice_ready',stage:'practice',game:0,practice_turns:3});
 assert(practice.includes('練習を始める'));assert(practice.includes('練習 3ターン'));assert(!practice.includes('ゲーム 0/3'));
 assert.equal(requests.filter(r=>r.path==='/api/followup/begin').length,startCount,'rendering never starts the clock');
 await elements.get('practice-begin').onclick();
 assert(requests.some(r=>r.path==='/api/followup/begin'&&r.data.step==='practice'));
 const practiceDone=mount({...collection,phase:'practice_finished',stage:'practice',game:0,practice_turns:3});
 assert(practiceDone.includes('本番を始める'));assert(!practiceDone.includes('アンケート'));
 await elements.get('main-begin').onclick();
 assert(requests.some(r=>r.path==='/api/followup/begin'&&r.data.step==='main'));
 mount(collection);
 assert(baseline.includes('支援なしのデータ収集'));assert(baseline.includes('最大30秒'));
 assert(!baseline.includes('支援を確認'));assert(!baseline.includes('id="followup-setup"'));
 assert(!baseline.includes('id="setup-goal"'));assert.equal(ui.panel({...collection,phase:'decision'}),'');
 assert.equal(elements.get('collection-begin').disabled,true);
 elements.get('collection-understood').checked=true;elements.get('collection-understood').onchange();
 assert.equal(elements.get('collection-begin').disabled,false);
 await elements.get('collection-start').onsubmit({preventDefault(){}});
 assert(requests.some(r=>r.path==='/api/followup/setup'&&r.data.step==='collection'));
 console.log('Study UI: settings submit correctly, zero budget is valid, and three games finish without a questionnaire.');
})().catch(e=>{console.error(e);process.exitCode=1});
