// Run alongside qa_remote.py with REMOTE_QA_FIXTURE_FILE pointing to the same temporary file.
const {chromium}=require('playwright');
const fs=require('node:fs');
(async()=>{
 const fixture=process.env.REMOTE_QA_FIXTURE_FILE;
 if(!fixture)throw Error('REMOTE_QA_FIXTURE_FILE is required');
 const deadline=Date.now()+90000;
 while(!fs.existsSync(fixture)){
  if(Date.now()>deadline)throw Error('HTTPS fixture did not start');
  await new Promise(r=>setTimeout(r,200));
 }
 const {origin,code}=JSON.parse(fs.readFileSync(fixture,'utf8'));
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1250,height:1000}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin,{timeout:20000});
  await page.locator('#entry').waitFor({state:'visible'});
  if(await page.locator('#admin-details').isVisible())throw Error('Public admin controls are visible');
  await page.locator('#code').fill(code);await page.locator('#participant-id').fill('HTTPS_BROWSER');
  await page.locator('#join').click();await page.locator('#understood').check();await page.locator('#ready').click();
  await page.locator('[data-choice="0"]').waitFor();await page.locator('[data-choice="0"]').click();
  await page.waitForFunction(()=>document.querySelector('#body')?.textContent.includes('あなたは投資しませんでした'),null,{timeout:25000});
  await page.locator('svg.wealth-chart').waitFor();
  await page.locator('#stop-participant').click();await page.locator('#confirm-stop').click();
  await page.waitForFunction(()=>document.querySelector('#body h3')?.textContent==='実験中止');
  if(errors.length)throw Error(errors.join('\n'));
  fs.writeFileSync(fixture.replace(/\.json$/,'.done'),'ok');
  console.log(JSON.stringify({real_https_browser:true,join_ready_choice_result_stop:true,public_admin_hidden:true,page_errors:errors}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
