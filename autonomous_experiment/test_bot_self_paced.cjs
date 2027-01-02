// Exercise the actual frontend handlers with a synthetic transport and DOM.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
const script=html.split('<script>')[1].split('</script>')[0];
const elements=new Map(),requests=[];let dynamic=[],clock=0,bundled=false,scrollCalls=0;
function element(id){return {id,value:'',dataset:{},checked:false,hidden:false,disabled:false,textContent:'',scrollIntoView(){if(id==='body')scrollCalls++},classList:{toggle(){}},get innerHTML(){return this.html||''},set innerHTML(v){this.html=v;if(id==='body'){
 for(const key of dynamic)elements.delete(key);dynamic=[];
 for(const m of v.matchAll(/id="([^"]+)"/g)){elements.set(m[1],element(m[1]));dynamic.push(m[1]);}
 this.buttons=[...v.matchAll(/data-choice="([01])"/g)].map(m=>({...element('choice'+m[1]),dataset:{choice:m[1]}}));
 }}};}
for(const m of html.split('<script>')[0].matchAll(/id="([^"]+)"/g))elements.set(m[1],element(m[1]));
elements.get('mode').value='human';elements.get('timing-profile').value='pilot20';
const storage=()=>({getItem(){return null},setItem(){},removeItem(){}});
let current={phase:'decision',stage:'practice',game:0,turn:1,mode:'bot',player_number:1,wealth:500,
 decision_progression:'confirmed',tentative_choice:null,submitted:false,published_distribution:null,
 time_to_public:0,deadline:20,server_time:0,durations:{decision:20,result:15,rest:120},game_summary:null};
const context={console,window:{requestAnimationFrame:fn=>fn()},localStorage:storage(),sessionStorage:storage(),performance:{now:()=>clock},Date,
 setInterval(){},document:{hidden:false,getElementById:id=>elements.get(id)||null,
 querySelectorAll:selector=>selector==='#remaining,[data-countdown]'?[elements.get('remaining')]:selector.includes('data-choice')?[...(elements.get('body').buttons||[]),...(selector.includes('final-choice')&&elements.has('final-choice')?[elements.get('final-choice')]:[])]:[]},
 fetch:async(path,opts)=>{const data=opts.body?JSON.parse(opts.body):null;requests.push({path,data});
 if(path==='/api/tentative')current={...current,tentative_choice:data.choice};
 if(path==='/api/choice')current={...current,phase:'result',deadline:23,result:{executed_choice:data.choice,choice_source:'participant',
 result:data.choice?'Success':'Not Invest',wealth_before:500,wealth_after:data.choice?580:550,num_invested:4,num_success:4,num_failed:0,num_not_invested:4,result_review_time:null}};
 return {status:200,headers:{get:()=> 'application/json'},json:async()=>path.startsWith('/api/state')?current:bundled&&path==='/api/choice'?{ok:true,state:current}:{ok:true}};}};
vm.createContext(context);vm.runInContext(script,context);
(async()=>{
 elements.get('mode').value='bot';elements.get('mode').onchange();
 assert.equal(elements.get('timing-profile').value,'bot_collection20');
 elements.get('mode').value='human';elements.get('mode').onchange();
 assert.equal(elements.get('timing-profile').value,'pilot20');
 context.input=current;vm.runInContext('state=input;auth={code:"QA",token:"synthetic"};shownAt=0;render(state)',context);
 assert(!elements.has('final-choice'));
 clock=3000;await vm.runInContext('submit(1)',context);
 assert.equal(requests[0].path,'/api/tentative');assert.equal(current.phase,'decision');
 assert(elements.has('final-choice'));assert(elements.get('body').innerHTML.includes('仮選択：投資する'));
 clock=5000;await vm.runInContext('submit(0)',context);
 assert.equal(current.phase,'decision');assert(elements.get('body').innerHTML.includes('仮選択：投資しない'));
 clock=8000;await elements.get('final-choice').onclick();
 assert.equal(requests.filter(r=>r.path==='/api/choice').length,1);
 assert.equal(requests.find(r=>r.path==='/api/choice').data.choice,0);
 assert.equal(current.phase,'result');assert(elements.get('body').innerHTML.includes('あなたは投資しませんでした'));
 assert.equal(elements.get('error').textContent,'');
 current={...current,phase:'decision',decision_progression:'single',tentative_choice:null,submitted:false,result:null};
 context.input=current;vm.runInContext('state=input;shownAt=0;render(state)',context);
 assert(!elements.has('final-choice'));assert(!elements.get('body').innerHTML.includes('仮選択'));
 const beforeTentative=requests.filter(r=>r.path==='/api/tentative').length;
 const beforePolls=requests.filter(r=>r.path.startsWith('/api/state')).length;bundled=true;
 clock=3000;await vm.runInContext('submit(1)',context);
 assert.equal(requests.filter(r=>r.path==='/api/tentative').length,beforeTentative);
 assert.equal(requests.filter(r=>r.path==='/api/choice').length,2);
 assert.equal(current.phase,'result');
 assert.equal(requests.filter(r=>r.path.startsWith('/api/state')).length,beforePolls,'returned state eliminates the extra browser round trip');
 current={...current,stage:'main',turn:16,main_turns:16,manual_game_summary:true,game_summary:{rank:2,wealth:1000,players:8}};
 context.input=current;vm.runInContext('state=input;render(state)',context);
 assert(elements.get('body').innerHTML.includes('投資した人数：4 人'));
 assert(!elements.get('body').innerHTML.includes('最終順位'));
 current={...current,manual_game_summary:false};context.input=current;vm.runInContext('state=input;render(state)',context);
 assert(elements.get('body').innerHTML.includes('最終順位'),'saved legacy sessions retain their original final screen');
 current={...current,study_id:'synthetic',support_revision:'qa',phase:'decision',turn:1,deadline:60,server_time:0};context.input=current;
 vm.runInContext("phaseKey='';key='';acceptState(input)",context);
 const firstScroll=scrollCalls;assert(firstScroll>0);
 current={...current,tentative_choice:1};context.input=current;vm.runInContext('acceptState(input)',context);
 assert.equal(scrollCalls,firstScroll,'provisional choice must not scroll away from the advice');
 current={...current,phase:'result',deadline:30};context.input=current;vm.runInContext('acceptState(input)',context);
 assert.equal(scrollCalls,firstScroll+1);assert(elements.get('remaining').innerHTML.includes('>30</b>'));
 assert(elements.get('remaining').innerHTML.includes('結果確認の残り時間'));
 console.log('Support confirmation and single-click collection both advance through their own endpoints.');
})().catch(e=>{console.error(e);process.exitCode=1});
