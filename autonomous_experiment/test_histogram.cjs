// Check the actual SVG's bar widths and tick positions, not only Python bin counts.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
const source=html.slice(html.indexOf('function histogram('),html.indexOf('function confirmation('));
const context={};vm.createContext(context);vm.runInContext(source,context);
for(const [low,high] of [[500,520],[500,580],[500.25,517.75],[500,5000]]){
  const bins=[{left:low,count:4},{left:low+5,count:4}];
  const svg=context.histogram({x_min:low,x_max:high,bins,bin_width:5});
  const domain=svg.match(/data-x-min="([^"]+)" data-x-max="([^"]+)"/);
  const displaySpan=Number(domain[2])-Number(domain[1]);
  const bars=[...svg.matchAll(/<rect x="([^"]+)" y="[^"]+" width="([^"]+)" height="[^"]+" fill="#058DC7"/g)];
  assert.equal(bars.length,2);
  for(const bar of bars)assert(Math.abs(Number(bar[2])/593*displaySpan-5)<1e-9);
  assert(Math.abs((Number(bars[1][1])-Number(bars[0][1]))/593*displaySpan-5)<1e-9);
  assert(svg.includes('stroke="white"'));assert(svg.includes('階級幅：５ポイント'));
  const labels=[...svg.matchAll(/y="446" text-anchor="middle" font-size="15">([^<]+)</g)].map(x=>Number(x[1].replaceAll(',','')));
  assert(labels.length>=2&&labels.length<=8);
  for(const v of labels)assert(Number.isInteger(v)&&v%10===0);
  for(let i=1;i<labels.length;i++)assert(Math.abs((labels[i]-labels[i-1])/5-Math.round((labels[i]-labels[i-1])/5))<1e-9);
  assert(!svg.includes('NaN'));assert(!svg.includes('Infinity'));
}
const equal=context.histogram({x_min:495,x_max:505,bins:[],bin_width:5});
assert(!equal.includes('fill="#058DC7"'));
const crowded={x_min:500,x_max:2500,bins:Array.from({length:400},(_,i)=>({left:500+i*5,count:i===0?8:0})),bin_width:5};
const enlarged=context.displayedHistogram(crowded,{study_id:'synthetic'});
assert(enlarged.includes('min-width:910px'));
assert(enlarged.includes('横にスクロール'));
assert.equal(context.displayedHistogram(crowded,{}),context.histogram(crowded));
assert.equal((enlarged.match(/fill="#058DC7"/g)||[]).length,1);
assert(html.includes('value="pilot20">今回の本番：判断20秒・結果15秒'));
console.log('Histogram SVG: five-point widths, aligned ticks, adjacent boundaries and equal-wealth case passed');
