const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const py=process.env.PYTHON_EXE||'python';
(async()=>{
const folder=fs.mkdtempSync(path.join(os.tmpdir(),'investment-browser-'));
const password=crypto.randomBytes(24).toString('hex');
const child=spawn(py,['-X','utf8',path.join(__dirname,'qa_host.py'),path.join(folder,'qa.sqlite3')],{windowsHide:true,env:{...process.env,EXPERIMENT_ADMIN_PASSWORD:password}});
let browser;
try{
 const port=await new Promise((resolve,reject)=>{let s='';child.stdout.on('data',d=>{s+=d.toString();if(s.includes('\n'))resolve(Number(s.trim()))});child.once('error',reject);child.once('exit',code=>reject(Error('host exited '+code)));setTimeout(()=>reject(Error('startup timeout')),10000).unref()});
 browser=await chromium.launch({channel:'msedge',headless:true});
 const admin=await browser.newPage({viewport:{width:1250,height:1000}});
 let errors=[];admin.on('pageerror',e=>errors.push(e.message));
 const login=async p=>{await p.locator('summary').click();await p.locator('#password').fill(password);await p.locator('#login').click();await p.locator('#admin-panel').waitFor({state:'visible'})};
 await admin.goto(`http://127.0.0.1:${port}/`);await login(admin);
 await admin.locator('#mode').selectOption('bot');await admin.locator('#rt-feedback').check();await admin.locator('#create').click();await admin.locator('#created').filter({hasText:'参加コード'}).waitFor();
 const code=(await admin.locator('#created').innerText()).split('：')[1].trim();
 const context=await browser.newContext({viewport:{width:1250,height:1000}});
 const participant=await context.newPage();participant.on('pageerror',e=>errors.push(e.message));
 await participant.goto(`http://127.0.0.1:${port}/`);await participant.locator('#code').fill(code);await participant.locator('#join').click();await participant.locator('#understood').check();await participant.locator('#ready').click();
 await admin.close(); // The server must advance while no administrator browser exists.
 await participant.waitForFunction(()=>document.querySelector('#body')?.textContent.includes('本番の準備'),{timeout:25000});
 await participant.locator('#understood').check();await participant.locator('#ready').click();
 await participant.locator('[data-choice="0"]').waitFor();await participant.locator('[data-choice="0"]').click();
 await participant.waitForFunction(()=>document.querySelector('#body')?.textContent.includes('非投資として進行'),{timeout:10000});
 await participant.screenshot({path:path.resolve('tmp/pdfs/runtime-participant.png'),fullPage:true});
 const admin2=await browser.newPage({viewport:{width:1250,height:1000}});await admin2.goto(`http://127.0.0.1:${port}/`);await login(admin2);
 await admin2.locator('[data-export]').waitFor();
 const downloadEvent=admin2.waitForEvent('download');await admin2.locator('[data-export]').first().click();const download=await downloadEvent;await download.saveAs(path.join(folder,'export.csv'));
 const csv=fs.readFileSync(path.join(folder,'export.csv'),'utf8');
 if(!csv.includes('intent_choice')||!csv.includes('participant'))throw Error('export missing participant records');
 await admin2.screenshot({path:path.resolve('tmp/pdfs/runtime-admin.png'),fullPage:true});
 // Exercise the terminal-screen navigation independently of the accelerated live host.
 await participant.evaluate(()=>render({...state,phase:'finished'}));await participant.locator('#leave').click();await participant.locator('#entry').waitFor({state:'visible'});
 if(errors.length)throw Error(errors.join('\n'));
 console.log(JSON.stringify({browser:'Edge headless',administrator_closed_during_practice:true,main_choice_submitted:true,relogin_and_csv:true,page_errors:errors,export_bytes:Buffer.byteLength(csv)}));
}finally{if(browser)await browser.close();child.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
