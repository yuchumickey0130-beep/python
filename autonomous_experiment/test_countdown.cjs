// Countdown labels, urgency and rendering must follow the existing server deadline.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
let seconds=100;
function element(){return {dataset:{},hidden:true,classes:new Set(),writes:0,
 classList:{toggle(name,on){if(on)this.owner.classes.add(name);else this.owner.classes.delete(name)}},
 set innerHTML(v){this.content=v;this.writes++},set textContent(v){this.content=v;this.writes++}}}
const els=[element(),element()];for(const el of els)el.classList.owner=el;
const ctx={Date:{now:()=>seconds*1000},offset:0,state:null,document:{querySelectorAll:()=>els}};
vm.createContext(ctx);vm.runInContext(html.slice(html.indexOf('function countdownMarkup()'),html.indexOf('setInterval(periodicPoll')),ctx);
let s={phase:'decision',deadline:160};
assert.equal(ctx.remainingPresentation(s,100).seconds,60);
assert.equal(ctx.remainingPresentation(s,144).urgency,'normal');
assert.equal(ctx.remainingPresentation(s,145).urgency,'warning');
assert.equal(ctx.remainingPresentation(s,155).urgency,'urgent');
assert.equal(ctx.remainingPresentation(s,161).seconds,0);
assert.equal(ctx.remainingPresentation({...s,phase:'result'},100).label,'結果確認の残り時間');
assert.equal(ctx.remainingPresentation({...s,deadline:null},100),null);
ctx.state=s;ctx.updateRemaining();ctx.updateRemaining();
assert(els.every(e=>!e.hidden&&e.writes===1));
seconds=155;ctx.updateRemaining();assert(els.every(e=>e.classes.has('countdown-urgent')&&e.content.includes('>5</b>')));
ctx.state={phase:'paused',deadline:null};ctx.updateRemaining();assert(els.every(e=>e.hidden));
assert.equal(s.deadline,160);assert.equal(s.phase,'decision');
console.log('Countdown follows unchanged deadlines, distinguishes phases, highlights urgency and avoids redundant DOM writes.');
