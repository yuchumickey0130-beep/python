/* Researcher-configured study UI. Individual models never enter this file. */
window.followupUI=(()=>{
  let launch=null,presenceBusy=false,commonPending=null;
  const phases=new Set(['setup_primary','setup_profile','game_setup','collection_setup','practice_ready','practice_finished','game_summary','followup_games_finished','paused']);
  const criteria=['なし','直前人数','直前成否','公開順位','公開首位差','公開からの経過','次の公開まで','投資履歴'];
  const goals=['固定しない','到達資産','１位','上位４位','最下位回避','最大罰金'];
  const defaultTargets=Array.from({length:8},(_,i)=>({value:1000+200*i,label:{1600:'全て非投資の目安',1800:'過去の４位の目安',2200:'過去の１位の目安'}[1000+200*i]||''}));
  const options=(values,selected,labels={})=>values.map(v=>`<option value="${esc(v)}"${v===selected?' selected':''}>${esc(labels[v]||v)}</option>`).join('');
  const number=(id,value,min=0,max=100000)=>`<input id="${id}" type="number" min="${min}" max="${max}" value="${esc(value??'')}" style="width:100%;padding:8px;margin:6px 0 12px">`;
  const select=(id,values,value,labels={})=>{
    const label={operator:'条件の範囲',result:'直前の投資結果',trend:'選択の履歴の条件',action:'条件に当てはまるときの行動'}[id.split('-').pop()];
    return `<select id="${id}"${label?` aria-label="${label}"`:''}>${options(values,value,labels)}</select>`;
  };
  const criterionLabels={'なし':'基準を固定しない','直前人数':'直前の投資人数','直前成否':'直前の投資の成功・失敗','公開順位':'公開時点の順位','公開首位差':'公開時点の首位との資産差','公開からの経過':'前回の公開からの経過ターン','次の公開まで':'次の公開までの残りターン','投資履歴':'自分のこれまでの選択'};
  const actionLabels={'確認のみ':'その情報を確認する','投資':'投資する','非投資':'投資しない'};
  const sentenceNumber=(id,value,min,max)=>`<input id="${id}" type="number" min="${min}" max="${max}" step="1" value="${esc(value)}" aria-label="${id.endsWith('length')?'連続する回数':'条件の数値'}">`;
  function criterion(prefix,value={key:'なし'},recommended=false){
    return `<fieldset style="border:1px solid #e6e9ef;border-radius:8px;padding:12px;margin-bottom:16px"><legend>${prefix.endsWith('main')?'主基準':'副基準'}${recommended?'：おすすめ（変更可）':''}</legend>
      <label>何を参考に選びたいですか？${select(prefix+'-key',criteria,value.key,criterionLabels)}</label>
      <p class="caption">下の文の枠を変えて、「どんなときに、どうしたいか」を決めてください。「その情報を確認する」なら、支援が人数や順位などの事実をお伝えします。条件に当てはまらないときの選び方は自由です。</p>
      <div id="${prefix}-history-method"><label>履歴の見方${select(prefix+'-method',['直近の連続回数','累積投資率80％以上／20％以下'],value.method==='rate'?'累積投資率80％以上／20％以下':'直近の連続回数')}</label></div>
      <div class="criterion-sentence">
        <div id="${prefix}-numeric"><span id="${prefix}-lead"></span>${sentenceNumber(prefix+'-threshold',value.threshold??4,0,100000)}<span id="${prefix}-unit"></span>${select(prefix+'-operator',['以上','以下'],value.operator||'以上')}<span>なら、</span></div>
        <div id="${prefix}-outcome"><span>直前の投資が</span>${select(prefix+'-result',['成功','失敗'],value.result||'成功',{'成功':'成功した','失敗':'失敗した'})}<span>なら、</span></div>
        <div id="${prefix}-history"><span id="${prefix}-history-lead"></span><div id="${prefix}-length-row">${sentenceNumber(prefix+'-length',value.length??3,1,16)}<span>回の選択が</span></div>${select(prefix+'-trend',['投資傾向','非投資傾向'],value.trend||'投資傾向')}<span>なら、</span></div>
        <div id="${prefix}-action-row">${select(prefix+'-action',['確認のみ','投資','非投資'],value.action||'確認のみ',actionLabels)}</div>
      </div><p id="${prefix}-help" class="caption"></p></fieldset>`;
  }
  function bindCriterion(prefix){
    function update(){
      const key=$(prefix+'-key').value,streak=$(prefix+'-method').value==='直近の連続回数';
      const numeric={'直前人数':['直前の投資人数が','人',0,8],'公開順位':['公開時点の順位が','位',1,8],'公開首位差':['公開時点の首位との資産差が','ポイント',0,100000],'公開からの経過':['前回の公開から','ターン',0,16],'次の公開まで':['次の公開まで残り','ターン',0,16]}[key];
      $(prefix+'-numeric').hidden=!numeric;$(prefix+'-outcome').hidden=key!=='直前成否';$(prefix+'-history').hidden=key!=='投資履歴';$(prefix+'-history-method').hidden=key!=='投資履歴';$(prefix+'-action-row').hidden=key==='なし';$(prefix+'-length-row').hidden=!streak;
      if(numeric){$(prefix+'-lead').textContent=numeric[0];$(prefix+'-unit').textContent=numeric[1];const input=$(prefix+'-threshold');input.min=numeric[2];input.max=numeric[3];if(input.value!==''&&(Number(input.value)<numeric[2]||Number(input.value)>numeric[3]))input.value=key==='公開順位'?4:numeric[3];}
      const operator=$(prefix+'-operator'),op=operator.value;operator.innerHTML=options(['以上','以下'],op,key==='公開順位'?{'以上':'以下（下位側）','以下':'以上（上位側）'}:{});operator.value=op;
      $(prefix+'-history-lead').textContent=streak?'直近':'このゲームのこれまでの投資率が';
      const trend=$(prefix+'-trend'),selected=trend.value;trend.innerHTML=options(['投資傾向','非投資傾向'],selected,streak?{'投資傾向':'すべて投資','非投資傾向':'すべて非投資'}:{'投資傾向':'80％以上','非投資傾向':'20％以下'});trend.value=selected;
      $(prefix+'-help').textContent={'なし':'決まった条件を設けずに進めます。','直前人数':'あなたを含む全員の、前ターンの投資人数を使います。例：５人以上なら、投資しない。','直前成否':'あなたが直前のターンに投資した場合の結果を使います。非投資の後は、この条件には当てはまりません。','公開順位':'直近の公開情報で分かる順位を使います。「５位以下」は５〜８位の下位側です。順位を絞れない場合は、確認する案内になります。','公開首位差':'直近の公開情報で分かる、首位とのポイント差を使います。差を絞れない場合は、確認する案内になります。','公開からの経過':'直近の公開情報が、何ターン前のものかを使います。','次の公開まで':'次に資産分布が公開されるまでの残りターン数を使います。','投資履歴':streak?'このゲームの直近の選択を使います。例：直近３回がすべて投資なら、その情報を確認する。':'このゲームの、今の選択をする前までの全選択を使います。20％より大きく80％より小さい間は、条件に当てはまりません。'}[key];
    }
    $(prefix+'-key').onchange=update;$(prefix+'-method').onchange=update;update();
  }
  function readCriterion(prefix){
    const key=$(prefix+'-key').value;
    if(['直前人数','公開順位','公開首位差','公開からの経過','次の公開まで'].includes(key)&&$(prefix+'-threshold').value==='')throw Error('文の中の条件の数値を入力してください。');
    if(key==='投資履歴'&&$(prefix+'-method').value==='直近の連続回数'&&$(prefix+'-length').value==='')throw Error('連続する回数を入力してください。');
    return {key,action:$(prefix+'-action').value,threshold:Number($(prefix+'-threshold').value),operator:$(prefix+'-operator').value,
      result:$(prefix+'-result').value,trend:$(prefix+'-trend').value,method:$(prefix+'-method').value==='直近の連続回数'?'streak':'rate',length:Number($(prefix+'-length').value)};
  }
  function goalFields(prefix,value,fineEnabled=true,assetTargets=null){
    const availableGoals=fineEnabled?goals:goals.filter(g=>g!=='最大罰金');
    const targets=assetTargets?.length?assetTargets:defaultTargets,selected=String(value.target||'');
    const values=['',...targets.map(t=>String(t.value))],labels={'':'目標の資産を選んでください'};
    for(const t of targets)labels[String(t.value)]=Number(t.value).toLocaleString('ja-JP')+'pt'+(t.label?'（'+t.label+'）':'');
    if(value.target>0&&!values.includes(selected)){values.push(selected);labels[selected]=Number(value.target).toLocaleString('ja-JP')+'pt（現在の設定を維持）';}
    return `<label>今回の目標${select(prefix+'-goal',availableGoals,value.goal,{'最大罰金':'想定罰金を予算内に収めたい','到達資産':'目標の資産まで増やしたい','固定しない':'目標を固定しない','１位':'１位を目指したい','上位４位':'上位４位に入りたい','最下位回避':'最下位を避けたい'})}</label><div id="${prefix}-target-row"><label>到達したい資産（ポイント）${select(prefix+'-target',values,selected,labels)}</label><p class="caption">1,600ptは全て非投資の約1,569ptを丸めた目安です。過去の順位の目安は、順位を保証するものではありません。</p></div><div id="${prefix}-budget-row"><label>想定罰金の予算額（円）${number(prefix+'-budget',value.goal==='最大罰金'?value.budget:'')}</label></div>`;
  }
  function settings(prefix,value,secondary=true,fineEnabled=true,assetTargets=null){
    return goalFields(prefix,value,fineEnabled,assetTargets)+criterion(prefix+'-main',value.main)+(secondary?criterion(prefix+'-secondary',value.secondary):'');
  }
  function bindGoal(prefix){
    const update=()=>{$(prefix+'-target-row').hidden=$(prefix+'-goal').value!=='到達資産';$(prefix+'-budget-row').hidden=$(prefix+'-goal').value!=='最大罰金';};
    $(prefix+'-goal').onchange=update;update();
  }
  function bindSettings(prefix,secondary=true){
    bindGoal(prefix);bindCriterion(prefix+'-main');if(secondary)bindCriterion(prefix+'-secondary');
  }
  function readGoal(prefix){
    const goal=$(prefix+'-goal').value;
    if(goal==='到達資産'&&!$(prefix+'-target').value)throw Error('目標額を入力してください。');
    if(goal==='最大罰金'&&!$(prefix+'-budget').value)throw Error('予算額を入力してください。０円も設定できます。');
    return {goal,target:Number($(prefix+'-target').value),budget:Number($(prefix+'-budget').value)};
  }
  function readSettings(prefix,secondary=true){
    return {...readGoal(prefix),main:readCriterion(prefix+'-main'),secondary:secondary?readCriterion(prefix+'-secondary'):{key:'なし'}};
  }
  function guide(s,game=s.game){
    if(s.study_kind==='collection'||!s.support_revision)return null;
    return s.support_guides?.find(g=>g.game===game)||(s.support_guide?.game===game?s.support_guide:null)||(s.next_support_guide?.game===game?s.next_support_guide:null)||s.support_review?.find(g=>g.game===game)?.guide||null;
  }
  function introduction(s,game){
    const g=guide(s,game);if(!g)return '';
    return `<section class="info" data-guide-intro="${esc(g.name)}"><h3>支援モデル「${esc(g.name)}」の紹介</h3><p>「${esc(g.name)}」です。あなたの目標や判断基準に沿って、選択の確認に使う情報をお伝えします。最後の判断はご自身で行えます。</p></section>`;
  }
  function banner(s){
    const g=guide(s,s.stage==='practice'?1:s.game);return g&&['practice_ready','practice_finished','decision','result','game_summary','paused','break'].includes(s.phase)?`<p class="caption" data-support-guide="${esc(g.name)}">支援モデル：<b>${esc(g.name)}</b>（${s.stage==='practice'?'練習':g.game+'ゲーム目'}）</p>`:'';
  }

  function render(s){
    if(s.phase==='practice_ready')return (s.study_kind==='collection'?'<h3>最初に操作を練習します</h3>':'<h3>支援の操作を練習します</h3><p>仮選択すると、主・副基準や目標に沿う助言を確認できます。選び直しや目標の変更も試せます。判断基準は練習後に見直せます。「この内容で確定する」を押すと結果へ進みます。</p>')+'<p>練習は３ターンです。練習の資産・選択履歴・投資回数は本番へ持ち越しません。本番は改めて500ポイントから始まります。</p><p>準備ができたら、下のボタンを押してください。</p><button id="practice-begin" class="primary">練習を始める</button>';
    if(s.phase==='practice_finished')return '<h3>練習が終了しました</h3><p>ここから本番の'+s.main_turns+'ターン×３ゲームを行います。練習の結果は持ち越さず、第１ゲームは500ポイントから始まります。</p><p>準備ができたら、下のボタンを押してください。</p><button id="main-begin" class="primary">本番を始める</button>';

    if(s.phase==='game_summary')return finalSummary(s)+advice({...s,support_messages:s.end_support_messages||[]})+'<hr><button id="summary-next" class="primary">次へ</button>';
    if(s.phase==='break'&&s.manual_game_summary)return surveyPanel(s)+(!s.external_surveys?.enabled||s.external_surveys.post_game_confirmed?`<h3>ゲーム${s.game+1}の準備</h3>${introduction(s,s.game+1)}<p>準備ができたら、次のゲームを始めてください。ここで休憩することもできます。</p><button id="ready" class="primary">ゲーム${s.game+1}を始める</button>`:'');
    if(s.game>1&&['collection_setup','game_setup'].includes(s.phase)&&s.manual_game_summary)return `<h3>ゲーム${s.game}/3</h3>${introduction(s,s.game)}<button id="continue-game" class="primary">ゲーム${s.game}を始める</button>`;
    if(s.phase==='break'&&s.external_surveys?.enabled){
      return finalSummary(s)+'<hr>'+surveyPanel(s)+(s.external_surveys.post_game_confirmed?
        `<h3>休憩と次のゲームの準備</h3><p>最低${esc(s.durations.rest)}秒の休憩と、準備確認の後に次へ進みます。</p>`+(s.ready?'<p class="success">準備完了を受け付けました。</p>':'<p><label><input type="checkbox" id="understood">準備ができました</label></p><button id="ready" class="primary" disabled>準備できました</button>'):'');
    }
    if(s.phase==='paused')return '<h3>途中の状態を保存しています</h3><p>ここから続けることも、閉じて別の日に再開することもできます。案内リンクと参加者IDはそのまま使えます。</p><button id="resume-followup" class="primary">続きから再開する</button>';
    if(s.phase==='collection_setup')return '<h3>支援なしのデータ収集</h3><form id="collection-start"><p><label><input type="checkbox" id="collection-understood">準備ができました</label></p><button id="collection-begin" class="primary" disabled>このゲームを始める</button></form>';
    if(s.phase==='setup_primary'||s.phase==='game_setup'){
      const first=s.phase==='setup_primary';return (first?introduction(s,1):introduction(s,s.game))+(first&&s.support_revision?`<p>３ゲームで、情報の示し方が異なる３種類の支援モデルを試します。名前は体験順に${(s.support_guides||[]).map(g=>`「${esc(g.name)}」`).join('・')}です。目標・判断基準は引き継ぎます。</p>`:'')+`<hr><h3>${first?esc(s.support_intro?.INIT_MAIN||'最初に、ご自身の目標と主基準を選んでください'):'今回の目標・基準を確認してください'}</h3><p>目標と、選ぶときに重視したい基準は別に設定できます。基準を固定しないこともできます。</p><form id="followup-setup">${settings('setup',s.pending_support_settings||s.support_settings,!first,s.fine_enabled!==false,s.asset_targets)}<button class="primary" type="submit">${first?(s.support_revision?'次へ：副基準を選ぶ':'次へ：過去の傾向を確認する'):'この設定でゲームを始める'}</button></form>`;
    }
    if(s.phase==='setup_profile'&&s.support_revision){
      const recommended=!!s.secondary_recommendation?.factor;
      return `<h3>副基準を選んでください</h3><p>${esc(recommended?s.support_intro?.INIT_MODEL||'これまでの選び方を参考にした、副基準のおすすめです。変更したり、設定しないこともできます。':'今回のデータでは、主基準に加えるおすすめを絞れませんでした。ご自身で副基準を選んだり、「なし」のまま進めたりできます。')}</p><form id="followup-profile">${criterion('profile-secondary',s.support_settings.secondary,recommended)}<p>${esc(s.support_intro?.INIT_SUB||'おすすめを使う場合は、条件と行動を確認してください。別の基準や「なし」も選べます。')}</p>${recommended?'<p class="caption">おすすめは情報の種類です。表示中の数値や方針は、ご自身に合わせて設定できます。</p>':''}<button type="submit" class="primary">設定を保存して練習へ</button></form>`;
    }
    if(s.phase==='setup_profile')return `<h3>過去のデータから見られた傾向の候補</h3><p>モデルが捉えた反応の候補です。実際の判断理由や、変わらない性格を決めるものではありません。合わない説明は採用しなくて構いません。</p><form id="followup-profile">${s.trait_candidates.length?s.trait_candidates.map((c,i)=>`<div class="info"><p>${esc(c.text)}</p><label>ご自身の感覚に近いですか？${select('trait-'+i,['判断できない','合う','一部合う','合わない'],'判断できない')}</label></div>`).join(''):'<p>今回のデータだけでは、安定して説明できる個別の傾向を十分に絞れませんでした。ご自身の目標と基準をもとに支援を使えます。</p>'}<p>ほかに気になる情報があれば、副基準として追加できます。</p>${criterion('profile-secondary',s.support_settings.secondary)}<button type="submit" class="primary">${s.stage==='practice'?'設定を保存して練習へ':'この設定でゲームを始める'}</button></form>`;
    if(s.phase==='followup_games_finished')return (s.manual_game_summary?'':finalSummary(s))+(s.end_support_messages||[]).map(m=>`<p>${esc(m.text)}</p>`).join('')+'<h3>３ゲームが終了しました</h3>'+review(s)+surveyPanel(s)+(!s.external_surveys?.enabled||s.external_surveys.final_confirmed?'<p>記録を保存しました。この画面は閉じて構いません。</p>':'<p>ゲームの記録は保存済みです。上のアンケートの案内を確認してください。</p>');
    return '';
  }
  function advice(s){
    const messages=(s.support_messages||[]).filter(m=>['criterion','goal','model','time'].includes(m.group)&&!['C_UNKNOWN','NORMAL_OTHER','RANK_PENDING'].includes(m.id));
    if(!s.support_revision)return messages.length?'<div aria-live="polite">'+messages.map(m=>`<p data-support-id="${esc(m.id)}">${esc(m.text)}</p>`).join('')+'</div>':'';
    const groups=new Map();for(const m of messages){if(!groups.has(m.group))groups.set(m.group,[]);groups.get(m.group).push(m);}
    return messages.length?'<div aria-live="polite">'+[...groups].map(([group,rows])=>`<section data-support-group="${esc(group)}"><h4 style="margin:14px 0 6px">${esc(s.support_headings?.[group]||'参考情報')}</h4>${rows.map(m=>`<p data-support-id="${esc(m.id)}">${esc(m.text)}</p>`).join('')}</section>`).join('')+'</div>':'';
  }
  function surveyPanel(s){
    const f=s.external_surveys;if(!f?.enabled)return '';
    const g=guide(s);
    let kind='post_game',heading=g?`${g.name}（ゲーム${s.game}）のアンケート`:`ゲーム${s.game}のアンケート`;
    if(f.post_game_confirmed){
      if(s.phase!=='followup_games_finished')return '<p class="success">ゲーム後アンケートの確認を保存しました。</p>';
      if(f.final_confirmed)return '<p class="success">アンケートの確認を保存しました。ご協力ありがとうございました。</p>';
      kind='final';heading='３ゲームの最終比較アンケート';
    }
    const url=kind==='post_game'?f.post_game_url:f.final_url;
    const action=url?`<p><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(heading)}を開く</a></p><p class="caption">別の画面で送信した後、この画面へ戻ってください。IDなどの記録用の項目は自動入力されています。</p><p><label><input type="checkbox" id="survey-sent">Googleフォームで送信しました</label></p><button id="survey-confirm" data-kind="${kind}" class="primary" disabled>送信したことを確認して次へ</button>`:
      '<p class="notice">フォーム準備中です。</p>'+(f.test_bypass?`<button id="survey-confirm" data-kind="${kind}" data-bypass="true">TEST用：アンケートを省略して進む</button>`:'<p>フォームが公開されるまで、ここで待機します。後日同じIDで再開できます。</p>');
    const skip=url&&f.test_bypass?`<p><button id="survey-bypass" data-kind="${kind}">TEST用：アンケートを省略して進む</button></p>`:'';
    return `<section class="info"><h3>${esc(heading)}</h3><p>１ゲームと直後のアンケート送信までは、なるべく同じ日に行ってください。</p>${action}${skip}<p class="caption">ここで保存するのは本人による送信確認です。回答内容はGoogleフォームへ保存されます。</p></section>`;
  }
  function review(s){
    if(!s.support_review?.length||(s.external_surveys?.enabled&&!s.external_surveys.post_game_confirmed))return '';
    return '<section><h3>３ゲームの支援を振り返る</h3><p>支援モデル名は体験した順番です。名前を開くと、このゲーム中に表示された助言を確認できます。</p>'+s.support_review.map(g=>{const name=g.guide?.name||guide(s,g.game)?.name;return `<details><summary>${name?esc(name)+'（'+g.game+'ゲーム目）':'ゲーム'+g.game}</summary>${g.turns.length?g.turns.map(t=>`<p><b>ターン${t.turn}</b></p>`+t.messages.map(m=>`<p>${esc(m.text)}</p>`).join('')).join(''):'<p>このゲームでは該当する助言の表示がありませんでした。</p>'}</details>`;}).join('')+'</section>';
  }
  function panel(s){
    if(!s.study_id||s.study_kind==='collection'||(!s.goal_editable&&!s.criteria_editable))return '';
    const value=s.pending_support_settings||s.support_settings;
    const boundary=s.phase==='practice_finished'||s.phase==='game_setup'||(s.phase==='break'&&s.game<3);
    const invitation=boundary?`<p class="goal-invitation">${esc(s.support_intro?.GAME_GOAL||'いろいろな目標で支援を試せるよう、ゲームごとに目標を変えてみませんか？ 変更は任意です。同じ目標を続けても構いません。')}</p>`:'';
    const beforeGame=['practice_ready','practice_finished','game_setup','game_summary','break'].includes(s.phase);
    const goalTitle=beforeGame?'次に使う目標を変更できます':'目標はゲーム中も変更できます';
    const goalHelp=beforeGame?'選び直したら「目標を保存する」を押してください。次の判断から使います。変更せずに続けることもできます。':'選び直したら「目標を保存する」を押してください。判断中は今回の支援から、結果表示中は次の判断から反映します。制限時間は延長されません。';
    const goal=s.goal_editable?`<section class="goal-editor"><h4>${goalTitle}</h4>${invitation}<p class="caption">${goalHelp}</p><form id="goal-form">${goalFields('goal-edit',s.support_settings,s.fine_enabled!==false,s.asset_targets)}<button type="submit">目標を保存する</button></form></section>`:'';
    const criteriaPanel=s.criteria_editable?`<details id="criteria-editor"><summary>主・副基準を変更する（練習の前後・ゲーム間のみ）</summary><p>下の文を変更して保存すると、次の判断から使います。変更せず、そのまま始めることもできます。</p><form id="criteria-form">${criterion('edit-main',value.main)}${criterion('edit-secondary',value.secondary)}<button type="submit">判断基準を保存する</button></form></details>`:'<p class="caption">主・副基準はこのゲーム中は変更できません。練習後・各ゲーム終了後の画面で変更できます。</p>';
    return goal+criteriaPanel+'<p id="settings-save-status" class="success" role="status" hidden></p>';
  }
  function bind(s){
    const post=async(path,data)=>{const x=await api(path,{code:auth.code,...data},auth.token);key='';if(x.state)acceptState(x.state);else await poll();};
    if($('practice-begin'))$('practice-begin').onclick=()=>act(()=>post('/api/followup/begin',{step:'practice'}));
    if($('main-begin'))$('main-begin').onclick=()=>act(()=>post('/api/followup/begin',{step:'main'}));
    if($('resume-followup'))$('resume-followup').onclick=()=>act(()=>post('/api/followup/presence',{resume:true}));
    if($('summary-next'))$('summary-next').onclick=()=>act(()=>post('/api/game-summary/next',{game:s.game}));
    if($('continue-game'))$('continue-game').onclick=()=>act(()=>post('/api/followup/setup',{step:s.study_kind==='collection'?'collection':'game',answers:s.study_kind==='collection'?{}:{settings:s.pending_support_settings||s.support_settings}}));
    if($('ready')&&s.manual_game_summary)$('ready').onclick=()=>act(()=>post('/api/ready',{}));
    if($('collection-start')){
      $('collection-understood').onchange=()=>{$('collection-begin').disabled=!$('collection-understood').checked;};
      $('collection-start').onsubmit=e=>{e.preventDefault();if($('collection-understood').checked)act(()=>post('/api/followup/setup',{step:'collection',answers:{}}));};
    }
    if($('followup-setup')){bindSettings('setup',s.phase!=='setup_primary');$('followup-setup').onsubmit=e=>{e.preventDefault();act(()=>post('/api/followup/setup',{step:s.phase==='setup_primary'?'primary':'game',answers:{settings:readSettings('setup',s.phase!=='setup_primary')}}))};}
    if($('followup-profile')){bindCriterion('profile-secondary');$('followup-profile').onsubmit=e=>{e.preventDefault();act(()=>post('/api/followup/setup',{step:'profile',answers:{secondary:readCriterion('profile-secondary'),...(s.support_revision?{}:{traits:Object.fromEntries(s.trait_candidates.map((c,i)=>[c.factor,$('trait-'+i).value]))})}}))};}
    const saved=text=>{if($('settings-save-status')){$('settings-save-status').hidden=false;$('settings-save-status').textContent=text;}};
    if($('goal-form')){bindGoal('goal-edit');$('goal-form').onsubmit=e=>{e.preventDefault();act(async()=>{await post('/api/followup/goal',{goal:readGoal('goal-edit')});saved('目標を保存しました。');})};}
    if($('criteria-form')){bindCriterion('edit-main');bindCriterion('edit-secondary');$('criteria-form').onsubmit=e=>{e.preventDefault();act(async()=>{await post('/api/followup/settings',{settings:{...(s.pending_support_settings||s.support_settings),main:readCriterion('edit-main'),secondary:readCriterion('edit-secondary')}});saved('判断基準を保存しました。次の判断から使います。');})};}
    if($('survey-sent'))$('survey-sent').onchange=()=>{$('survey-confirm').disabled=!$('survey-sent').checked;};
    if($('survey-confirm'))$('survey-confirm').onclick=()=>act(()=>post('/api/followup/survey-confirm',{kind:$('survey-confirm').dataset.kind,bypass:$('survey-confirm').dataset.bypass==='true'}));
    if($('survey-bypass'))$('survey-bypass').onclick=()=>act(()=>post('/api/followup/survey-confirm',{kind:$('survey-bypass').dataset.kind,bypass:true}));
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
    $('join-form').onsubmit=e=>{e.preventDefault();act(async()=>{
      const path=launch.code_entry?'/api/protocol/start':launch.common?'/api/followup/common/start':'/api/followup/start';
      const result=await api(path,{...(launch.code_entry?{entry_code:$('code').value.trim().toUpperCase()}:launch.common?{}:{study:launch.study,invite:launch.invite}),participant_label:$('participant-id').value.trim()});
      auth={code:result.code,token:result.token,study_id:result.study_id,entry_code:launch.code_entry?$('code').value.trim().toUpperCase():null};savedAuth=auth;localStorage.setItem(authStorageKey,JSON.stringify(auth));key='';phaseKey='';if(result.state)acceptState(result.state);else await poll();
    })};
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
  return {handles:(phase,s)=>phases.has(phase)||(phase==='break'&&(s?.external_surveys?.enabled||s?.manual_game_summary)),render,advice,panel,banner,bind,configure,codes:codeList};
})();
