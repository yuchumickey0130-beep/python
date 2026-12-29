/* Researcher-configured study UI. Individual models never enter this file. */
window.followupUI=(()=>{
  let launch=null,presenceBusy=false,commonPending=null;
  const phases=new Set(['setup_primary','setup_profile','game_setup','collection_setup','followup_games_finished','paused']);
  const criteria=['なし','直前人数','直前成否','公開順位','公開首位差','公開からの経過','次の公開まで','投資履歴'];
  const goals=['固定しない','到達資産','１位','上位４位','最下位回避','最大罰金'];
  const options=(values,selected)=>values.map(v=>`<option value="${esc(v)}"${v===selected?' selected':''}>${esc(v)}</option>`).join('');
  const number=(id,value,min=0,max=100000)=>`<input id="${id}" type="number" min="${min}" max="${max}" value="${esc(value??'')}" style="width:100%;padding:8px;margin:6px 0 12px">`;
  const select=(id,values,value)=>`<select id="${id}">${options(values,value)}</select>`;
  function criterion(prefix,value={key:'なし'}){
    return `<fieldset style="border:1px solid #e6e9ef;border-radius:8px;padding:12px;margin-bottom:16px"><legend>${prefix.endsWith('main')?'主基準':'副基準'}</legend>
      <label>判断に使う情報${select(prefix+'-key',criteria,value.key)}</label>
      <div id="${prefix}-numeric"><div class="columns"><label>基準値${number(prefix+'-threshold',value.threshold??4)}</label><label>比較${select(prefix+'-operator',['以上','以下'],value.operator||'以上')}</label></div></div>
      <div id="${prefix}-outcome"><label>直前の結果${select(prefix+'-result',['成功','失敗'],value.result||'成功')}</label></div>
      <div id="${prefix}-history"><label>判定方法${select(prefix+'-method',['直近の連続回数','累積投資率80％以上／20％以下'],value.method==='rate'?'累積投資率80％以上／20％以下':'直近の連続回数')}</label><div id="${prefix}-length-row"><label>連続回数${number(prefix+'-length',value.length??3,1,16)}</label></div><label>条件${select(prefix+'-trend',['投資傾向','非投資傾向'],value.trend||'投資傾向')}</label><p class="caption">連続回数は直近の選択を使います。累積割合はこのゲームの過去の全選択を使い、20〜80％の間は傾向の判定を保留します。</p></div>
      <div id="${prefix}-action-row"><label>条件に当てはまるときの方針${select(prefix+'-action',['確認のみ','投資','非投資'],value.action||'確認のみ')}</label></div></fieldset>`;
  }
  function bindCriterion(prefix){
    function update(){const key=$(prefix+'-key').value;$(prefix+'-numeric').hidden=!['直前人数','公開順位','公開首位差','公開からの経過','次の公開まで'].includes(key);$(prefix+'-outcome').hidden=key!=='直前成否';$(prefix+'-history').hidden=key!=='投資履歴';$(prefix+'-action-row').hidden=key==='なし';$(prefix+'-length-row').hidden=$(prefix+'-method').value!=='直近の連続回数';}
    $(prefix+'-key').onchange=update;$(prefix+'-method').onchange=update;update();
  }
  function readCriterion(prefix){
    const key=$(prefix+'-key').value;
    return {key,action:$(prefix+'-action').value,threshold:Number($(prefix+'-threshold').value),operator:$(prefix+'-operator').value,
      result:$(prefix+'-result').value,trend:$(prefix+'-trend').value,method:$(prefix+'-method').value==='直近の連続回数'?'streak':'rate',length:Number($(prefix+'-length').value)};
  }
  function settings(prefix,value,secondary=true,fineEnabled=true){
    const availableGoals=fineEnabled?goals:goals.filter(g=>g!=='最大罰金');
    return `<label>今回の目標${select(prefix+'-goal',availableGoals,value.goal)}</label><div id="${prefix}-target-row"><label>到達したい資産（ポイント）${number(prefix+'-target',value.target||'')}</label></div><div id="${prefix}-budget-row"><label>想定罰金の予算額（円）${number(prefix+'-budget',value.goal==='最大罰金'?value.budget:'')}</label></div>${criterion(prefix+'-main',value.main)}${secondary?criterion(prefix+'-secondary',value.secondary):''}`;
  }
  function bindSettings(prefix,secondary=true){
    const update=()=>{$(prefix+'-target-row').hidden=$(prefix+'-goal').value!=='到達資産';$(prefix+'-budget-row').hidden=$(prefix+'-goal').value!=='最大罰金';};
    $(prefix+'-goal').onchange=update;update();bindCriterion(prefix+'-main');if(secondary)bindCriterion(prefix+'-secondary');
  }
  function readSettings(prefix,secondary=true){
    const goal=$(prefix+'-goal').value;
    if(goal==='到達資産'&&!$(prefix+'-target').value)throw Error('目標額を入力してください。');
    if(goal==='最大罰金'&&!$(prefix+'-budget').value)throw Error('予算額を入力してください。０円も設定できます。');
    return {goal,target:Number($(prefix+'-target').value),budget:Number($(prefix+'-budget').value),main:readCriterion(prefix+'-main'),secondary:secondary?readCriterion(prefix+'-secondary'):{key:'なし'}};
  }
  function condition(s){
    const single=s.decision_progression==='single';
    return `<h3>ゲーム ${s.game}/3</h3><p>このゲームは${s.main_turns}ターンです。４人以下の投資では全員成功、５人以上では４人が成功します。</p><p>各ゲームは500ポイントから始まります。投資額はその時点の資産の10％です。500ポイントなら、非投資で550、投資成功で580、失敗では500になります。</p><p>判断は最大${esc(s.durations?.decision??60)}秒です。${single?'「投資する」「投資しない」を押すと、その選択を確定してすぐ結果へ進みます。仮選択や追加の確定操作はありません。未選択のまま締切になると自動非投資になります。':'まず仮選択して支援を確認し、「この内容で確定する」を押すとすぐ結果へ進みます。締切時は最後の仮選択を採用し、未選択なら非投資になります。'}結果は${esc(s.durations?.result??15)}秒表示します。</p><details><summary>今回の成功抽選</summary><table><tr><th>投資人数（あなたを含む）</th><th>あなたの成功確率</th></tr>${s.condition_table.map(r=>`<tr><td>${r.n}人</td><td>約${(r.human*100).toFixed(1)}％</td></tr>`).join('')}</table><p class="caption">投資した場合の確率です。今回の人数は結果が出るまで分かりません。</p></details><p>${s.fine_enabled===false?'今回は罰金なしです。１〜３位の報酬想定は3,000円・1,500円・1,000円、４〜８位は０円です。':'今回は罰金ありです。１〜３位の報酬想定は3,000円・1,500円・1,000円、４位は０円、５〜８位の罰金想定は投資回数×最終順位×10円です。'}実際のお金の支払いや徴収はありません。</p>`;
  }
  function render(s){
    if(s.phase==='break'&&s.external_surveys?.enabled){
      return finalSummary(s)+'<hr>'+surveyPanel(s)+(s.external_surveys.post_game_confirmed?
        `<h3>休憩と次のゲームの準備</h3><p>最低${esc(s.durations.rest)}秒の休憩と、準備確認の後に次へ進みます。</p>`+(s.ready?'<p class="success">準備完了を受け付けました。</p>':'<p><label><input type="checkbox" id="understood">準備ができました</label></p><button id="ready" class="primary" disabled>準備できました</button>'):'');
    }
    if(s.phase==='paused')return '<h3>途中の状態を保存しています</h3><p>ここから続けることも、閉じて別の日に再開することもできます。案内リンクと参加者IDはそのまま使えます。</p><button id="resume-followup" class="primary">続きから再開する</button>';
    if(s.phase==='collection_setup')return '<h3>支援なしのデータ収集</h3><p>あなた１人とBot７体で、16ターンのゲームを３回行います。判断への助言は表示しません。各ゲームで相手を抽選し直します。判断は最大20秒、結果表示は15秒、ゲーム間は最低２分休憩します。途中で閉じても同じIDで続きから再開できます。</p><p>資産分布が公開される間隔は２〜５ターンです。公開時に表示される匿名のヒストグラムと自分の資産を参考にできます。他の人の個別の資産は表示しません。</p>'+condition(s)+'<form id="collection-start"><p><label><input type="checkbox" id="collection-understood">ルールと今回の罰金条件を確認しました</label></p><button id="collection-begin" class="primary" disabled>このゲームを始める</button></form>';
    if(s.phase==='setup_primary'||s.phase==='game_setup'){
      const first=s.phase==='setup_primary';return condition(s)+`<hr><h3>${first?'最初に、ご自身の目標と主基準を選んでください':'今回の目標・基準を確認してください'}</h3><p>目標と、選ぶときに重視したい基準は別に設定できます。基準を固定しないこともできます。</p><form id="followup-setup">${settings('setup',s.pending_support_settings||s.support_settings,!first,s.fine_enabled!==false)}<button class="primary" type="submit">${first?'次へ：過去の傾向を確認する':'この設定でゲームを始める'}</button></form>`;
    }
    if(s.phase==='setup_profile')return `<h3>過去のデータから見られた傾向の候補</h3><p>モデルが捉えた反応の候補です。実際の判断理由や、変わらない性格を決めるものではありません。合わない説明は採用しなくて構いません。</p><form id="followup-profile">${s.trait_candidates.length?s.trait_candidates.map((c,i)=>`<div class="info"><p>${esc(c.text)}</p><label>ご自身の感覚に近いですか？${select('trait-'+i,['判断できない','合う','一部合う','合わない'],'判断できない')}</label></div>`).join(''):'<p>今回のデータだけでは、安定して説明できる個別の傾向を十分に絞れませんでした。ご自身の目標と基準をもとに支援を使えます。</p>'}<p>ほかに気になる情報があれば、副基準として追加できます。</p>${criterion('profile-secondary',s.support_settings.secondary)}<button type="submit" class="primary">この設定でゲームを始める</button></form>`;
    if(s.phase==='followup_games_finished')return finalSummary(s)+(s.end_support_messages||[]).map(m=>`<p>${esc(m.text)}</p>`).join('')+'<h3>３ゲームが終了しました</h3>'+review(s)+surveyPanel(s)+(!s.external_surveys?.enabled||s.external_surveys.final_confirmed?'<p>記録を保存しました。この画面は閉じて構いません。</p>':'<p>ゲームの記録は保存済みです。上のアンケートの案内を確認してください。</p>');
    return '';
  }
  function advice(s){
    return s.support_messages.length?'<div aria-live="polite">'+s.support_messages.map(m=>`<p data-support-id="${esc(m.id)}">${esc(m.text)}</p>`).join('')+'</div>':'';
  }
  function surveyPanel(s){
    const f=s.external_surveys;if(!f?.enabled)return '';
    let kind='post_game',heading=`ゲーム${s.game}のアンケート`;
    if(f.post_game_confirmed){
      if(s.phase!=='followup_games_finished')return '<p class="success">ゲーム後アンケートの確認を保存しました。</p>';
      if(f.final_confirmed)return '<p class="success">アンケートの確認を保存しました。ご協力ありがとうございました。</p>';
      kind='final';heading='３ゲームの最終比較アンケート';
    }
    const url=kind==='post_game'?f.post_game_url:f.final_url;
    const action=url?`<p><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${heading}を開く</a></p><p class="caption">別の画面で送信した後、この画面へ戻ってください。</p><p><label><input type="checkbox" id="survey-sent">Googleフォームで送信しました</label></p><button id="survey-confirm" data-kind="${kind}" class="primary" disabled>送信したことを確認して次へ</button>`:
      '<p class="notice">フォーム準備中です。</p>'+(f.test_bypass?`<button id="survey-confirm" data-kind="${kind}">TEST用：アンケートを省略して進む</button>`:'<p>フォームが公開されるまで、ここで待機します。後日同じIDで再開できます。</p>');
    return `<section class="info"><h3>${heading}</h3><p>１ゲームと直後のアンケート送信までは、なるべく同じ日に行ってください。</p>${action}<p class="caption">ここで保存するのは本人による送信確認です。回答内容はGoogleフォームへ保存されます。</p></section>`;
  }
  function review(s){
    if(!s.support_review?.length)return '';
    return '<details><summary>ゲーム１〜３の助言を見返す</summary>'+s.support_review.map(g=>`<details><summary>ゲーム${g.game}</summary>${g.turns.length?g.turns.map(t=>`<p><b>ターン${t.turn}</b></p>`+t.messages.map(m=>`<p>${esc(m.text)}</p>`).join('')).join(''):'<p>このゲームでは該当する助言の表示がありませんでした。</p>'}</details>`).join('')+'</details>';
  }
  function panel(s){
    if(!s.study_id||s.study_kind==='collection'||phases.has(s.phase)||s.phase==='finished')return '';
    if(!s.settings_editable)return '<p class="caption">判断基準の変更はロック中です。仮選択後・結果確認中に変更できます。</p>';
    return `<details id="criteria-editor"><summary>次の判断からの目標・基準を見直す</summary><p>今回表示中の支援には反映せず、次の判断から使います。</p>${s.pending_support_settings?'<p class="success">次の判断からの変更を保存済みです。</p>':''}<form id="criteria-form">${settings('edit',s.pending_support_settings||s.support_settings,true,s.fine_enabled!==false)}<button type="submit">変更を保存する</button></form></details>`;
  }
  function bind(s){
    const post=async(path,data)=>{await api(path,{code:auth.code,...data},auth.token);key='';await poll();};
    if($('resume-followup'))$('resume-followup').onclick=()=>act(()=>post('/api/followup/presence',{resume:true}));
    if($('collection-start')){
      $('collection-understood').onchange=()=>{$('collection-begin').disabled=!$('collection-understood').checked;};
      $('collection-start').onsubmit=e=>{e.preventDefault();if($('collection-understood').checked)act(()=>post('/api/followup/setup',{step:'collection',answers:{}}));};
    }
    if($('followup-setup')){bindSettings('setup',s.phase!=='setup_primary');$('followup-setup').onsubmit=e=>{e.preventDefault();act(()=>post('/api/followup/setup',{step:s.phase==='setup_primary'?'primary':'game',answers:{settings:readSettings('setup',s.phase!=='setup_primary')}}))};}
    if($('followup-profile')){bindCriterion('profile-secondary');$('followup-profile').onsubmit=e=>{e.preventDefault();act(()=>post('/api/followup/setup',{step:'profile',answers:{secondary:readCriterion('profile-secondary'),traits:Object.fromEntries(s.trait_candidates.map((c,i)=>[c.factor,$('trait-'+i).value]))}}))};}
    if($('criteria-form')){bindSettings('edit');$('criteria-form').onsubmit=e=>{e.preventDefault();act(()=>post('/api/followup/settings',{settings:readSettings('edit')}))};}
    if($('survey-sent'))$('survey-sent').onchange=()=>{$('survey-confirm').disabled=!$('survey-sent').checked;};
    if($('survey-confirm'))$('survey-confirm').onclick=()=>act(()=>post('/api/followup/survey-confirm',{kind:$('survey-confirm').dataset.kind}));
    $('pause-followup').hidden=!s.study_id||!['decision','result'].includes(s.phase);
    $('pause-followup').onclick=()=>act(()=>post('/api/followup/presence',{pause:true}));
  }
  async function configure(value){
    if(!value?.study&&!value?.invite){
      if(launch)return;
      if(!commonPending)commonPending=api('/api/followup/common/meta').then(meta=>{
        if(meta.enabled&&!launch)return configure({study:meta.study_id,code_entry:true});
      }).catch(()=>{});
      return commonPending;
    }
    if(!value?.study||(!value?.invite&&!value?.common&&!value?.code_entry))return;
    if(launch?.study===value.study&&launch?.invite===value.invite&&launch?.common===value.common&&launch?.code_entry===value.code_entry)return;
    launch=value;authStorageKey='repeat-investment-followup-'+(launch.common||launch.code_entry?'common':launch.invite);savedAuth=stored(authStorageKey);auth=null;showEntry();
    $('code').closest('label').hidden=!launch.code_entry;
    $('code').required=!!launch.code_entry;
    if(launch.common||launch.code_entry){$('participant-id').placeholder='配布されたIDをすべて入力';$('participant-id').pattern='[A-Za-z0-9_\\-]{4,32}';}
    $('followup-notice').hidden=false;
    $('followup-notice').innerHTML=`<h3>支援システムの試用</h3><p>案内された参加者IDを入力してください。基本設定は自動で割り当てられます。</p><details><summary>説明と同意</summary><p>経済的なリスクを伴う選択の傾向と、本人の目標・基準に沿う支援の使われ方を調べる研究です。18歳以上の、案内を受けた方を対象とします。</p><p>過去の実験記録から準備したモデルを用い、11ターンの対Botゲームを３回行います。３ゲームとも通常の成功抽選で行います。罰金の有無は以前の学習用実験に合わせ、各ゲーム前に表示します。ゲーム間で日を分けて続けられます。１ゲームと直後のGoogleフォームへの送信までは、なるべく同じ日に行ってください。回答の目安は2027年１月15日です。</p><p>選択、資産、判断時間・結果確認時間、支援の提示、基準の変更を記録します。各ゲーム後の質問紙を３回、最終比較の質問紙を１回、Googleフォームで回答していただきます。支援は利益を保証するものではなく、最終的な選択はご自身で行います。実際の報酬の支払いや罰金の徴収はありません。</p><p>参加は任意です。参加しないこと、途中でやめることによる不利益はありません。</p><p>記録は研究用IDで管理し、氏名等の対応情報と分けます。Streamlitと外部の非公開データベースを利用し、質問紙はGoogleフォームで回収して、研究担当者が管理します。卒業論文・修士段階の同じ研究目的の解析・研究発表に用い、個人を特定できる形では公表しません。</p><p>実施者：安立優月／研究責任者：清野健。問い合わせや参加・データ利用の撤回は、案内メッセージへの返信でお知らせください。個別削除の申し出は最終参加の翌日から14日以内にお願いします。画面の「中止」は記録の削除とは別です。</p></details><p><label><input type="checkbox" id="followup-consent">説明を読み、任意の参加と記録の研究利用に同意します</label></p><button id="reenter-followup" type="button" class="small">IDを入力して入り直す</button>`;
    if(launch.common||launch.code_entry)$('followup-notice').innerHTML=$('followup-notice').innerHTML
      .replace('<h3>支援システムの試用</h3>','<h3>反復投資課題</h3>')
      .replace('<p>過去の実験記録から準備したモデルを用い、','<p><b>初めて参加する方：</b>支援なしで16ターン×３ゲームを行います。判断は最大20秒で、確定するとすぐ結果へ進みます。結果表示は15秒、ゲーム間の休憩は最低２分です。７体のBotと対戦し、３ゲームとも通常の成功抽選です。罰金の有無は配布IDに設定され、開始前に確認できます。このデータから後日モデルを準備します。今回のデータ収集には支援試用のフォーム待機はありません。</p><p><b>過去のデータがある方の支援試用：</b>過去の実験記録から準備したモデルを用い、');
    if(launch.code_entry)$('followup-notice').innerHTML=$('followup-notice').innerHTML
      .replace('案内された参加者IDを入力してください。基本設定は自動で割り当てられます。','案内された参加コードと参加者IDを入力してください。収集用／支援用などの設定は研究担当者が参加コードに指定しています。開始前に今回のルールを表示します。')
      .replace('判断は最大20秒で、確定するとすぐ結果へ進みます。','判断は最大20秒で、投資／非投資を押すとそのまま確定し、すぐ結果へ進みます。')
      .replace('罰金の有無は配布IDに設定され、','罰金の有無は参加コードに設定され、');
    $('join-form').onsubmit=e=>{e.preventDefault();act(async()=>{
      const path=launch.code_entry?'/api/protocol/start':launch.common?'/api/followup/common/start':'/api/followup/start';
      const result=await api(path,{...(launch.code_entry?{entry_code:$('code').value.trim().toUpperCase()}:launch.common?{}:{study:launch.study,invite:launch.invite}),participant_label:$('participant-id').value.trim(),consent:$('followup-consent').checked});
      auth={code:result.code,token:result.token,study_id:result.study_id,entry_code:launch.code_entry?$('code').value.trim().toUpperCase():null};savedAuth=auth;localStorage.setItem(authStorageKey,JSON.stringify(auth));key='';phaseKey='';await poll();
    })};
    $('reenter-followup').onclick=()=>{auth=null;savedAuth=null;state=null;localStorage.removeItem(authStorageKey);showEntry();};
  }
  async function heartbeat(){
    if(presenceBusy||!auth||!state?.study_id||['finished','followup_games_finished','paused'].includes(state.phase))return;
    presenceBusy=true;
    try{await api('/api/followup/presence',{code:auth.code,pause:document.hidden},auth.token);if(document.hidden){key='';await poll();}}catch(e){error(e)}finally{presenceBusy=false;}
  }
  window.addEventListener('experiment-launch',()=>configure(window.experimentLaunch));
  const params=new URLSearchParams(window.location.search);configure(window.experimentLaunch||{study:params.get('study'),invite:params.get('invite')});
  document.addEventListener('visibilitychange',heartbeat);setInterval(heartbeat,5000);
  $('prepare-followup').onclick=()=>act(async()=>{
    const result=await api('/api/admin/followup/create',{},adminToken);
    const base=window.experimentPublicUrl||window.location.href.split('?')[0];
    const links=result.invitations;
    $('followup-links').innerHTML='<p>全員に共通URL・上で発行した支援用参加コードを送り、各自の参加者IDと一緒に入力してもらってください。３ゲームとも通常の成功抽選で、罰金の有無は学習時の設定を引き継ぎます。</p><label>共通URL<input type="text" readonly value="'+esc(base)+'"></label><button id="download-invites">参加者一覧を保存</button><table><tr><th>参加者ID</th><th>状態</th></tr>'+links.map(row=>`<tr><td>${esc(row.participant_id)}</td><td>${row.started?'開始済み':'未開始'}</td></tr>`).join('')+'</table>';
    $('download-invites').onclick=()=>{
      const csv='participant_id,started\r\n'+links.map(row=>[row.participant_id,String(row.started)].map(v=>'"'+v.replace(/"/g,'""')+'"').join(',')).join('\r\n');
      const url=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
      const a=document.createElement('a');a.href=url;a.download='participant_status_private.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    };
  });
  async function codeList(){
    const rows=await api('/api/admin/protocol/entries',null,adminToken);
    $('protocol-codes').innerHTML='<table><tr><th>参加コード</th><th>用途</th><th>条件</th></tr>'+rows.map(r=>`<tr><td>${esc(r.entry_code)}</td><td>${r.is_test?'テスト：':''}${r.kind==='collection'?'データ収集':'支援試用'}</td><td>${r.main_turns}ターン×３／最大${r.durations.decision}秒<br>${r.kind==='support'?'罰金は学習時と同じ':r.fine_enabled?'罰金あり':'罰金なし'}</td></tr>`).join('')+'</table>';
  }
  if($('create-protocol')){
    $('protocol-kind').onchange=()=>{$('protocol-fine').disabled=$('protocol-kind').value==='support';};
    $('create-protocol').onclick=()=>act(async()=>{await api('/api/admin/protocol/create',{kind:$('protocol-kind').value,fine_enabled:$('protocol-fine').value==='yes',is_test:$('protocol-test').checked},adminToken);await codeList();});
    $('reload-protocol').onclick=()=>act(codeList);
  }
  if(typeof adminToken!=='undefined'&&adminToken&&$('protocol-codes'))act(codeList);
  return {handles:(phase,s)=>phases.has(phase)||(phase==='break'&&s?.external_surveys?.enabled),render,advice,panel,bind,configure,codes:codeList};
})();
