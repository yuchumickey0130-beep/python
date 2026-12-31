/* Streamlit v1 component protocol; serialize requests so clicks cannot be lost to polling. */
(()=>{
  let active=null,ready=false,serial=0,resume=null;
  const queue=[],boot=crypto.randomUUID();
  const send=(type,fields={})=>parent.postMessage({isStreamlitMessage:true,type,...fields},'*');
  const transmit=()=>{active.attempt++;active.sentAt=Date.now();send('streamlit:setComponentValue',{value:{...active.message,attempt:active.attempt},dataType:'json'});};
  const flush=()=>{if(!ready||active||!queue.length)return;active=queue.shift();transmit();};
  window.experimentBridge=(path,data=null,token='')=>new Promise((resolve,reject)=>{
    const item={message:{id:boot+':'+(++serial),path,data,token},resolve,reject,attempt:0,sentAt:0,queuedAt:Date.now()};
    const priority=x=>x.message.path==='/api/followup/presence'||x.message.data===null?1:0;
    const position=queue.findIndex(x=>priority(x)>priority(item));
    if(position<0)queue.push(item);else queue.splice(position,0,item);flush();
  });
  let height=0;
  // The document element is at least as tall as the iframe viewport. Measuring
  // it would prevent the frame from shrinking after a long setup/result page.
  const resize=()=>{const next=Math.max(500,Math.ceil(document.body.getBoundingClientRect().height));if(Math.abs(next-height)>2){height=next;send('streamlit:setFrameHeight',{height:next});}};
  window.addEventListener('message',event=>{
    if(event.source!==parent||event.data?.type!=='streamlit:render')return;
    ready=false;const response=event.data.args?.response;
    if(event.data.args?.public_app_url)window.experimentPublicUrl=event.data.args.public_app_url;
    if(event.data.args?.followup_study&&event.data.args?.followup_invite){
      window.experimentLaunch={study:event.data.args.followup_study,invite:event.data.args.followup_invite};
      window.dispatchEvent(new Event('experiment-launch'));
    }
    if(active&&response?.id===active.message.id){const completed=active;active=null;
      if(typeof console!=='undefined')console.debug('investment_latency',JSON.stringify({path:completed.message.path.split('?')[0],roundtrip_ms:Date.now()-completed.sentAt,queue_ms:completed.sentAt-completed.queuedAt,server_ms:response.server_duration_ms??null}));
      completed.resolve(response);}
    clearTimeout(resume);resume=setTimeout(()=>{ready=true;flush();},100);
    resize();
  });
  setInterval(()=>{if(active&&ready&&Date.now()-active.sentAt>=8000)transmit();},500);
  window.addEventListener('DOMContentLoaded',()=>{
    const sound=document.getElementById('phase-sound');
    if(sound){const row=sound.closest('p');row.hidden=true;row.nextElementSibling.hidden=true;}
    send('streamlit:componentReady',{apiVersion:1});
    new ResizeObserver(resize).observe(document.body);resize();
  });
})();
