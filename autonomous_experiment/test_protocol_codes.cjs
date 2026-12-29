const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ids=['prepare-followup','create-protocol','reload-protocol','protocol-kind','protocol-fine','protocol-test','protocol-codes'];
const elements=new Map(ids.map(id=>[id,{id,value:'',checked:false,disabled:false,innerHTML:''}]));
elements.get('protocol-kind').value='collection';elements.get('protocol-fine').value='no';
const rows=[],calls=[];
const context={console,URLSearchParams,window:{location:{search:''},addEventListener(){}},document:{hidden:false,addEventListener(){}},setInterval(){},
 $:id=>elements.get(id)||null,esc:x=>String(x??''),act:f=>f(),adminToken:'synthetic-admin',
 api:async(path,data)=>{calls.push({path,data});
  if(path==='/api/admin/protocol/create')rows.push({entry_code:'QA-'+rows.length,kind:data.kind,is_test:data.is_test,fine_enabled:data.fine_enabled,main_turns:data.kind==='collection'?16:11,durations:{decision:data.kind==='collection'?20:60}});
  return path.endsWith('/entries')?rows:path.endsWith('/meta')?{enabled:false}:{};}};
vm.createContext(context);vm.runInContext(fs.readFileSync(__dirname+'/followup_ui.js','utf8'),context);
(async()=>{
 await elements.get('create-protocol').onclick();
 elements.get('protocol-kind').value='support';elements.get('protocol-kind').onchange();
 assert(elements.get('protocol-fine').disabled);
 await elements.get('create-protocol').onclick();
 assert.equal(rows.length,2);
 const html=elements.get('protocol-codes').innerHTML;
 assert(html.includes('QA-0')&&html.includes('QA-1'));assert(html.includes('最大20秒')&&html.includes('最大60秒'));
 assert(html.includes('データ収集')&&html.includes('支援試用'));
 console.log('Administrator can issue collection and support codes together and retain both.');
})().catch(e=>{console.error(e);process.exitCode=1});
