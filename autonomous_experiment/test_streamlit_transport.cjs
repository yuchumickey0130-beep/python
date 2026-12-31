// Component protocol regression: initialization, serialized follow-up and lost-message retry.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
(async()=>{
  let now=1000,contentHeight=600,resizeCallback;
  const listeners={},sent=[],timeouts=new Map(),intervals=[];
  let nextTimer=0;
  const parent={postMessage:message=>sent.push(message)};
  const context={parent,crypto:{randomUUID:()=> 'test-boot'},Date:{now:()=>now},
    document:{documentElement:{scrollHeight:600},body:{getBoundingClientRect:()=>({height:contentHeight})},getElementById:()=>null},
    ResizeObserver:class{constructor(fn){resizeCallback=fn}observe(){}},
    setTimeout:fn=>{timeouts.set(++nextTimer,fn);return nextTimer},
    clearTimeout:id=>timeouts.delete(id),setInterval:fn=>intervals.push(fn)};
  context.window={addEventListener:(name,fn)=>listeners[name]=fn};
  vm.runInNewContext(fs.readFileSync(__dirname+'/streamlit_transport.js','utf8'),context);
  const render=response=>listeners.message({source:parent,data:{type:'streamlit:render',args:{response}}});
  const advance=()=>{const pending=[...timeouts.values()];timeouts.clear();pending.forEach(fn=>fn())};
  const requests=()=>sent.filter(x=>x.type==='streamlit:setComponentValue');
  listeners.DOMContentLoaded();
  assert.equal(sent[0].type,'streamlit:componentReady');
  const frameHeights=()=>sent.filter(x=>x.type==='streamlit:setFrameHeight').map(x=>x.height);
  assert.equal(frameHeights().at(-1),600);
  contentHeight=1400;resizeCallback();assert.equal(frameHeights().at(-1),1400);
  context.document.documentElement.scrollHeight=1400;
  contentHeight=700;resizeCallback();assert.equal(frameHeights().at(-1),700,'frame must shrink after a long page');
  const first=context.window.experimentBridge('/api/ready',{});
  assert.equal(requests().length,0);
  render();advance();assert.equal(requests().length,1);
  let second;
  first.then(()=>{second=context.window.experimentBridge('/api/state')});
  const firstId=requests()[0].value.id;
  render({id:firstId,status:200,body:{}});await first;await Promise.resolve();
  assert.equal(requests().length,1,'follow-up must wait for the render to settle');
  advance();assert.equal(requests().length,2);
  const secondId=requests()[1].value.id;
  now+=8500;intervals.forEach(fn=>fn());
  assert.equal(requests().length,3);assert.equal(requests()[2].value.id,secondId);
  assert.equal(requests()[2].value.attempt,2);
  render({id:'old-response',status:200});advance();
  render({id:secondId,status:200,body:{phase:'decision'}});
  assert.equal((await second).body.phase,'decision');
  advance();
  const third=context.window.experimentBridge('/api/state');
  const thirdId=requests().at(-1).value.id;
  const heartbeat=context.window.experimentBridge('/api/followup/presence',{});
  const passive=context.window.experimentBridge('/api/state');
  const action=context.window.experimentBridge('/api/choice',{});
  render({id:thirdId,status:200,body:{}});await third;advance();
  assert.equal(requests().at(-1).value.path,'/api/choice','participant action precedes queued polling and heartbeat');
  render({id:requests().at(-1).value.id,status:200,body:{}});await action;advance();
  assert.equal(requests().at(-1).value.path,'/api/followup/presence','heartbeat is not starved by passive polling');
  render({id:requests().at(-1).value.id,status:200,body:{}});await heartbeat;advance();
  assert.equal(requests().at(-1).value.path,'/api/state');
  render({id:requests().at(-1).value.id,status:200,body:{}});await passive;
  assert(sent.filter(x=>x.type==='streamlit:setFrameHeight').every(x=>x.height>=500));
  console.log('Streamlit transport: initialization, queue ordering and retry checks passed');
})().catch(error=>{console.error(error);process.exitCode=1});
