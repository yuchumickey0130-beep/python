"""Rule-based support: participant criteria, public facts, and frozen models."""
import math

FEATURES=('H','S','F','N','R','T','D','CT')
CRITERIA=('なし','直前人数','直前成否','公開順位','公開首位差','公開からの経過','次の公開まで','投資履歴')
GOALS=('到達資産','１位','上位４位','最下位回避','最大罰金','固定しない')
FACTOR={'直前人数':'N','直前成否':'SF','公開順位':'R','公開首位差':'T','公開からの経過':'D','次の公開まで':'D','投資履歴':'H'}
GROUPS={'C':'criterion','N':'number','SF':'outcome','PUBLIC':'public','TIME':'time','H':'history',
        'GOAL':'goal','RANK':'goal','BUDGET':'goal','MODEL':'model','CRITERION':'criterion','NORMAL':'criterion'}
HEADINGS={'criterion':'🧭 判断基準','number':'👥 直前の投資人数','outcome':'📋 直前の結果',
          'public':'📊 公開情報','time':'⏱ 判断時間','history':'📋 選択の履歴',
          'goal':'🎯 目標','model':'💡 過去の選び方からの参考情報'}
HEADINGS['time']='⏱ 時間の使い方'


def prediction_state(session,player,history,distribution):
    """Frozen choice predictions using only information available before each choice."""
    model=session['participant_profile']['prediction']
    x,_=features(session,player,history,distribution)
    current=probability(model,x)
    previous=None
    if history:
        last=history[-1]
        previous=last.get('support_prediction_probability')
        if previous is None and all(k in last for k in ('last_published_wealths','last_published_period','period')):
            # Compatibility with earlier records: reconstruct the previous
            # pre-choice view, never substitute the current publication.
            old_player=dict(player,published=last['last_published_wealths'],published_turn=last['last_published_period'])
            old_session=dict(session,turn=last['period'])
            old_x,_=features(old_session,old_player,history[:-1],distribution)
            previous=probability(model,old_x)
    return dict(probability=current,previous_probability=previous,
                change_pp=None if previous is None else 100*(current-previous))


def model_notifications(session,prediction,choice,rules):
    if session.get('stage')=='practice':return []
    settings=rules.get('settings',{})
    if session['turn']<settings.get('モデル通知の開始ターン',4):return []
    intensity=session.get('support_intensity','B')
    option=rules.get('intensities',{}).get(intensity)
    if option is None:return []
    p=prediction['probability'];ids=[]
    # A 50% tie is not a disagreement. Tolerance only handles float rounding.
    if option['mismatch_enabled'] and abs(p-.5)>1e-12:
        if choice==1 and p<=option['lower']+1e-12:ids.append('MODEL_LOW')
        if choice==0 and p>=option['upper']-1e-12:ids.append('MODEL_HIGH')
    delta=prediction['change_pp']
    threshold=option.get('change_threshold_pp')
    if threshold is not None and delta is not None and abs(delta)+1e-9>=threshold:
        ids.append('MODEL_UP' if delta>0 else 'MODEL_DOWN')
    return ids


def probability(model,x):
    z=float(model['intercept'])+sum(float(model['beta'].get(f,0))*float(x.get(f,0)) for f in FEATURES)
    return 1/(1+math.exp(-max(-700,min(700,z))))


def validate_criterion(value):
    if not isinstance(value,dict) or value.get('key') not in CRITERIA:raise ValueError('判断基準を選び直してください。')
    key=value['key'];result=dict(key=key)
    if key=='なし':return result
    action=value.get('action','確認のみ')
    if action not in ('投資','非投資','確認のみ'):raise ValueError('基準の行動を確認してください。')
    result['action']=action
    if key=='直前成否':
        if value.get('result') not in ('成功','失敗'):raise ValueError('成功／失敗を選んでください。')
        result['result']=value['result']
    elif key=='投資履歴':
        if value.get('trend') not in ('投資傾向','非投資傾向'):raise ValueError('履歴の傾向を選んでください。')
        if value.get('method') not in ('streak','rate'):raise ValueError('履歴の判定方法を選んでください。')
        result.update(trend=value['trend'],method=value['method'])
        length=value.get('length',3)
        if type(length) is not int or not 1<=length<=16:raise ValueError('連続回数は１〜16回にしてください。')
        result['length']=length
    else:
        op=value.get('operator');number=value.get('threshold')
        if op not in ('以上','以下') or type(number) not in (int,float) or not math.isfinite(number):
            raise ValueError('基準の数値と比較方法を確認してください。')
        limit=8 if key in ('直前人数','公開順位') else 100000 if key=='公開首位差' else 16
        minimum=1 if key=='公開順位' else 0
        if not minimum<=number<=limit:raise ValueError('基準の数値が範囲外です。')
        result.update(operator=op,threshold=number)
    return result


def validate_settings(value):
    if not isinstance(value,dict) or value.get('goal') not in GOALS:raise ValueError('目標を選び直してください。')
    result=dict(goal=value['goal'],main=validate_criterion(value.get('main')),secondary=validate_criterion(value.get('secondary',{'key':'なし'})))
    for name in ('target','budget'):
        number=value.get(name,0)
        if type(number) not in (int,float) or not math.isfinite(number) or not 0<=number<=100000:
            raise ValueError('目標額・予算額を確認してください。')
        result[name]=number
    if result['goal']=='到達資産' and result['target']<=0:raise ValueError('目標額を入力してください。')
    return result


def public_bounds(player,distribution):
    values=player.get('published')
    if values is None:return dict(rank=None,gap=None,bottom=None,fourth_margin=None,rank_margins={})
    own=values[player['number']-1]
    bins=distribution(values)['bins']
    if not bins:return dict(rank=(1,8),gap=(0,0),bottom=True,fourth_margin=(0,0),rank_margins={k:(0,0) for k in range(1,9)})
    origin=bins[0]['left']  # The histogram's published minimum-value origin.
    index=min(len(bins)-1,int((own-origin)/5))
    above=sum(b['count'] for b in bins[index+1:])
    rank=(1+above,above+bins[index]['count'])
    gap=(max(0,bins[-1]['left']-own),max(0,bins[-1]['left']+5-own))
    bottom=own==origin
    cumulative=0;margins={}
    for bar in reversed(bins):
        for k in range(cumulative+1,cumulative+bar['count']+1):margins[k]=(own-(bar['left']+5),own-bar['left'])
        cumulative+=bar['count']
    if rank[0]==rank[1]:margins[rank[0]]=(0,0)
    margins[8]=(own-origin,own-origin)
    return dict(rank=rank,gap=gap,bottom=bottom,fourth_margin=margins[4],rank_margins=margins)


def margin_fact(margin,label):
    if margin is None:return ''
    low,high=map(float,margin)
    if low==high==0:return label+'と同額です。'
    lo,hi=math.floor(low),math.ceil(high)
    if low>=0:
        if lo==hi:return f'{label}を約{lo}ポイント上回っています。'
        return f'{label}を約{lo}〜{hi}ポイント上回っています。' if lo>0 else f'{label}以上で、差は約{hi}ポイント以内です。'
    if high<=0:
        if lo==hi:return f'{label}まで、あと約{-lo}ポイントです。'
        return f'{label}まで、あと約{-hi}〜{-lo}ポイントです。' if hi<0 else f'{label}以下で、差は約{-lo}ポイント以内です。'
    return f'{label}との差は、約{-lo}ポイント下〜約{hi}ポイント上の範囲です。'


def fourth_margin_fact(bounds):return margin_fact(bounds.get('fourth_margin'),'上位４位のボーダー')


def rank_comparison(goal,bounds):
    if goal=='上位４位':
        rank=bounds['rank'];tied=rank==(1,8) and bounds['gap']==(0,0)
        protected=rank is not None and (tied or rank[1]<=4)
        target,label=(5,'５位相当の資産') if protected else (4,'上位４位のボーダー')
        return margin_fact(bounds['rank_margins'].get(target),label),('４位・５位の目安' if rank is None else label)
    if goal=='最下位回避':
        target,label=(7,'７位相当の資産') if bounds['bottom'] is True else (8,'最下位の資産')
        return margin_fact(bounds['rank_margins'].get(target),label),('最下位・７位の目安' if bounds['rank'] is None else label)
    return None,'首位'


def features(session,player,history,distribution):
    n=len(history);investments=sum(r.get('executed_choice')==1 for r in history)
    previous=history[-1] if history else None
    bounds=public_bounds(player,distribution)
    upcoming=next((t for t in player.get('schedule',[]) if t>=session['turn']),None)
    median=session.get('participant_profile',{}).get('ct_median',5.)
    ct=[math.log1p(r['result_review_time'] if r.get('result_review_time') is not None and not r.get('result_timing_interrupted',r.get('timing_interrupted')) else median) for r in history]
    x=dict(H=math.log((investments+1)/(n-investments+1)),S=int(bool(previous and previous['result']=='Success')),
        F=int(bool(previous and previous['result']=='Failure')),N=previous['num_invested'] if previous else 0,
        R=bounds['rank'][0] if bounds['rank'] else 1,T=bounds['gap'][0] if bounds['gap'] else 0,
        D=upcoming-session['turn'] if upcoming is not None else 0,
        CT=ct[-1]-sum(ct[:-1])/len(ct[:-1]) if len(ct)>1 else 0)
    return x,bounds


def history_trend(criterion,history):
    choices=[r['executed_choice'] for r in history]
    if not choices:return None,'まだ履歴がありません'
    if criterion.get('method')=='rate':
        rate=sum(choices)/len(choices)
        trend='投資傾向' if rate>=.8 else '非投資傾向' if rate<=.2 else None
        return trend,f'このゲームの過去{len(choices)}回の投資率は{rate*100:.0f}％です'
    length=criterion.get('length',3)
    if len(choices)<length:return None,f'直近{length}回の履歴はまだそろっていません'
    tail=choices[-length:]
    trend='投資傾向' if all(tail) else '非投資傾向' if not any(tail) else None
    label='投資' if trend=='投資傾向' else '非投資'
    return trend,f'直近{length}回は{label}が続いています' if trend else f'直近{length}回の選択は投資と非投資が混在しています'


def condition(criterion,ctx):
    key=criterion['key']
    if key=='なし':return False
    if key=='直前成否':
        if not ctx['previous']:return None
        expected='Success' if criterion['result']=='成功' else 'Failure'
        return ctx['previous']['result']==expected
    if key=='投資履歴':
        trend,_=history_trend(criterion,ctx['history'])
        return None if trend is None else trend==criterion['trend']
    ranges={'公開順位':ctx['bounds']['rank'],'公開首位差':ctx['bounds']['gap']}
    if key in ranges:
        interval=ranges[key]
        if interval is None:return None
        low,high=interval;target=criterion['threshold']
        if criterion['operator']=='以上':return True if low>=target else False if high<target else None
        return True if high<=target else False if low>target else None
    value={'直前人数':ctx['x']['N'] if ctx['previous'] else None,
        '公開からの経過':ctx['age'],'次の公開まで':ctx['x']['D'] if ctx.get('next_publication') is not None else None}[key]
    if value is None:return None
    return value>=criterion['threshold'] if criterion['operator']=='以上' else value<=criterion['threshold']


def describe(c):
    if c['key']=='なし':return '未設定'
    action={'投資':'投資する','非投資':'投資しない','確認のみ':'その情報を確認する'}[c['action']]
    if c['key']=='投資履歴':
        positive=c['trend']=='投資傾向'
        condition=(f'直近{c.get("length",3)}回の選択がすべて'+('投資' if positive else '非投資')) if c.get('method')=='streak' else ('このゲームのこれまでの投資率が'+('80％以上' if positive else '20％以下'))
        return condition+'なら、'+action
    if c['key']=='直前成否':return '直前の投資が'+c['result']+'したなら、'+action
    value=f'{c["threshold"]:g}';op=c['operator']
    if c['key']=='公開順位':
        condition='公開時点の順位が'+value+'位'+('以下（下位側）' if op=='以上' else '以上（上位側）')
    else:
        lead,unit={'直前人数':('直前の投資人数が','人'),'公開首位差':('公開時点の首位との資産差が','ポイント'),
                   '公開からの経過':('前回の公開から','ターン'),'次の公開まで':('次の公開まで残り','ターン')}[c['key']]
        condition=lead+value+unit+op
    return condition+'なら、'+action


def criterion_fact(c,ctx,player):
    """Report observed information without turning a conditional rule into its inverse."""
    key=c['key']
    if key=='直前人数':return f"直前の投資人数は{ctx['x']['N']:g}人です。" if ctx['previous'] else ''
    if key=='直前成否':return {'Success':'直前の投資は成功でした。','Failure':'直前の投資は失敗でした。','Not Invest':'直前の選択は非投資でした。'}[ctx['previous']['result']] if ctx['previous'] else ''
    if key=='投資履歴':
        if not ctx['history'] or (c.get('method')=='streak' and len(ctx['history'])<c.get('length',3)):return ''
        return history_trend(c,ctx['history'])[1]+'。'
    if key=='公開からの経過':
        if ctx['age'] is None:return ''
        return '直前のターン終了時に資産情報が公開されました。' if ctx['age']==0 else f"前回の公開から{ctx['age']}ターン経過しています。"
    if key=='次の公開まで':
        if ctx['next_publication'] is None:return ''
        return 'このターンの結果で資産情報が公開されます。' if ctx['x']['D']==0 else f"次の公開まで残り{ctx['x']['D']}ターンです。"
    if key in ('公開順位','公開首位差'):
        interval=ctx['bounds']['rank' if key=='公開順位' else 'gap']
        if interval is None:return ''
        low,high=interval
        if key=='公開順位':
            if ctx['bounds']['rank']==(1,8) and ctx['bounds']['gap']==(0,0):fact='全員同じ資産で、同率１位です。'
            else:fact=f'あなたの順位は{low:g}位です。' if low==high else f'あなたの順位は{low:g}〜{high:g}位と読み取れます。'
        else:
            low,high=math.floor(low),math.ceil(high)
            fact=f'首位との差は{low:g}ポイントです。' if low==high else f'首位との差は約{low:g}〜{high:g}ポイントです。'
        return f"ターン{player['published_turn']}終了時の公開情報では、"+fact
    return ''


def rt_state(session,player,history,rt,settings=None):
    settings=settings or {}
    fresh=player.get('published_turn')==session['turn']-1
    past=[r['response_time'] for r in history if r.get('fresh_public_before')==fresh and
          r.get('response_time') is not None and not r.get('decision_timing_interrupted',r.get('timing_interrupted'))]
    direction=None;streak=0
    if session['turn']>=settings.get('時間のカウント開始',4) and past and rt is not None and not session.get('timing_interrupted'):
        mean=sum(past)/len(past);difference=rt-mean
        if abs(difference)>=max(settings.get('時間差の絶対基準（秒）',1),settings.get('時間差の相対基準',.1)*mean):direction='short' if difference<0 else 'long'
        if direction:
            streak=1
            for row in reversed(history):
                if row['period']<settings.get('時間のカウント開始',4) or row.get('support_rt_direction')!=direction:break
                streak+=1
    return direction,streak


def ct_state(history,settings=None,schedule=None):
    """Compare each completed review only with earlier reviews of its public condition."""
    settings=settings or {}
    start=settings.get('結果確認時間のカウント開始',settings.get('時間のカウント開始',4))
    absolute=settings.get('結果確認時間差の絶対基準（秒）',settings.get('時間差の絶対基準（秒）',1))
    relative=settings.get('結果確認時間差の相対基準',settings.get('時間差の相対基準',.1))
    prior={'HIGH':[],'LOW':[]};states=[]
    for row in history:
        value=row.get('result_review_time');visibility=row.get('visibility_condition');period=row.get('period')
        if visibility not in prior and schedule is not None:visibility='HIGH' if period in schedule else 'LOW'
        valid=(type(period) is int and type(value) in (int,float) and math.isfinite(value) and value>=0 and visibility in prior
               and not row.get('result_timing_interrupted',row.get('timing_interrupted'))
               and row.get('result_exit_source') not in ('timeout','automatic','auto'))
        mean=sum(prior[visibility])/len(prior[visibility]) if visibility in prior and prior[visibility] else None
        direction=None
        if valid and mean is not None and period>=start and abs(value-mean)>=max(absolute,relative*mean):
            direction='short' if value<mean else 'long'
        states.append(dict(direction=direction,value=value if valid else None,mean=mean,period=period))
        if valid:prior[visibility].append(value)
    if not states:return dict(direction=None,streak=0,value=None,mean=None,period=None)
    current=dict(states[-1]);streak=0
    if current['direction']:
        expected=current['period']
        for row in reversed(states):
            if row['period']!=expected or row['direction']!=current['direction']:break
            streak+=1;expected-=1
    current['streak']=streak
    return current


def messages(session,player,history,choice,rt,rules,distribution):
    constants=rules.get('settings',{})
    practice=session.get('stage')=='practice'
    setting=session['support_settings'];main=setting['main'];secondary=setting['secondary']
    x,bounds=features(session,player,history,distribution)
    previous=history[-1] if history else None
    age=session['turn']-1-player['published_turn'] if player.get('published_turn') is not None else None
    ctx=dict(x=x,bounds=bounds,previous=previous,age=age,history=history,next_publication=next((t for t in player.get('schedule',[]) if t>=session['turn']),None))
    m,z=condition(main,ctx),condition(secondary,ctx)
    ids=[];fields={};facts={}
    add=lambda name:ids.append(name) if name not in ids else None
    action=lambda c:1 if c.get('action')=='投資' else 0 if c.get('action')=='非投資' else None
    mismatch=lambda c,a:a is True and action(c) is not None and action(c)!=choice
    entries=[('MAIN',main,m),('SUB',secondary,z)]
    main_fact=criterion_fact(main,ctx,player);sub_fact=criterion_fact(secondary,ctx,player)
    if m is True and z is True and action(main) is not None and action(secondary) is not None and action(main)!=action(secondary):
        add('C_CONFLICT')
    elif mismatch(main,m) and mismatch(secondary,z):add('C_BOTH')
    else:
        for role,c,applies in entries:
            fact=main_fact if role=='MAIN' else sub_fact
            if c['key']=='なし' or not fact:continue
            # A threshold selects when to compare choices, never a converse rule.
            # Checking information means showing that information, not asking
            # the participant to go and find it elsewhere.
            name='C_'+role+('_INFO' if applies is not True or action(c) is None else '' if mismatch(c,applies) else '_MATCH')
            add(name)
            if not name.endswith('_INFO'):facts[name]=fact
    if 'C_CONFLICT' in ids or 'C_BOTH' in ids:
        combined=''.join(dict.fromkeys(criterion_fact(c,ctx,player) for _,c,a in entries if a is True))
        facts[ids[0]]=combined
    profile=session['participant_profile']
    predicted=probability(profile['prediction'],x)
    if 'intensities' not in rules:
        if not practice and session['turn']>=constants.get('モデル通知の開始ターン',4) and predicted<=constants.get('投資予測の下限',.2) and choice==1:add('MODEL_LOW')
        if not practice and session['turn']>=constants.get('モデル通知の開始ターン',4) and predicted>=constants.get('投資予測の上限',.8) and choice==0:add('MODEL_HIGH')
    direction,streak=rt_state(session,player,history,rt,constants)
    if not practice and session['turn']>=constants.get('時間通知の最短ターン',6) and streak>=constants.get('時間の連続回数',3):
        flag='短時間の継続を通知' if direction=='short' else '長時間の継続を通知'
        if direction and constants.get(flag)=='はい':
            add('TIME_SHORT' if direction=='short' else 'TIME_LONG')
            fresh=player.get('published_turn')==session['turn']-1
            past=[r['response_time'] for r in history if r.get('fresh_public_before')==fresh and r.get('response_time') is not None
                  and not r.get('decision_timing_interrupted',r.get('timing_interrupted'))]
            fields.update(時間連続回数=constants.get('時間の連続回数',3),今回判断時間=f'{rt:.1f}',判断平均時間=f'{sum(past)/len(past):.1f}')
    ct=ct_state(history,constants,player.get('schedule'))
    ct_required=constants.get('結果確認時間の連続回数',constants.get('時間の連続回数',3))
    if not practice and constants.get('結果確認時間の通知')=='はい' and ct['period']==session['turn']-1 and ct['direction'] and ct['streak']>=ct_required:
        add('TIME_CT_SHORT' if ct['direction']=='short' else 'TIME_CT_LONG')
        fields.update(結果確認連続回数=ct_required,直前結果確認時間=f"{ct['value']:.1f}",結果確認平均時間=f"{ct['mean']:.1f}")
    wealth=player['wealth'];remaining=(session.get('practice_turns',3) if practice else session.get('main_turns',16))-session['turn']
    target=setting['target'];goal=setting['goal']
    if goal=='到達資産':
        hold=wealth*1.1**(remaining+1);fail_hold=wealth*1.1**remaining
        success=wealth*1.16**(remaining+1);hold_success=wealth*1.1*1.16**remaining
        if wealth>=target:add('GOAL_REACHED')
        elif hold>=target:add('GOAL_MARGIN' if fail_hold>=target else 'GOAL_SAFE')
        elif success<target:add('GOAL_IMPOSSIBLE')
        elif hold_success<target:add('GOAL_NEED')
        else:add('GOAL_OPTIONS')
        fields.update(目標額=round(target),非投資到達=round(hold))
    if goal in ('１位','上位４位','最下位回避'):
        goal_name={'１位':'１位になる','上位４位':'上位４位に入る','最下位回避':'最下位を避ける'}[goal]
        rank_fact=criterion_fact({'key':'公開順位'},ctx,player)
        gap_fact,comparison_label=rank_comparison(goal,bounds)
        if gap_fact is None:gap_fact=criterion_fact({'key':'公開首位差'},ctx,player)
        prefix=f"ターン{player['published_turn']}終了時の公開情報では、"
        fields['順位目標の事実']=rank_fact+(gap_fact[len(prefix):] if gap_fact.startswith(prefix) else gap_fact)
        fields.update(順位目標の名前=goal_name,
            順位目標の比較先=comparison_label,
            順位目標の判定内容={'１位':'１位になっている','上位４位':'上位４位に入っている','最下位回避':'最下位を避けられている'}[goal],
            順位目標の達成状況={'１位':'１位です','上位４位':'上位４位に入っています','最下位回避':'最下位を避けられています'}[goal],
            順位目標の未達状況={'１位':'目標の１位にはまだ届いていません','上位４位':'まだ上位４位には入っていません','最下位回避':'最も資産が少ない位置にいます'}[goal])
        if bounds['rank'] is None:add('RANK_WAIT')
        else:
            tied=bounds['rank']==(1,8) and bounds['gap']==(0,0)
            if goal=='最下位回避':inside=None if tied or bounds['bottom'] is None else not bounds['bottom']
            else:
                low,high=(1,1) if tied else bounds['rank'];threshold=1 if goal=='１位' else 4
                inside=True if high<=threshold else False if low>threshold else None
            add('RANK_REACHED' if inside is True else 'RANK_BELOW' if inside is False else 'RANK_UNCERTAIN')
    if goal=='最大罰金' and session.get('fine_enabled',True):
        n=sum(r['executed_choice']==1 for r in history);k=n+choice;budget=setting['budget']
        before=80*n;after=80*k
        if before>budget:add('BUDGET_OLD_OVER')
        elif after>budget:add('BUDGET_NEW_OVER')
        elif k==0:add('BUDGET_ZERO')
        elif after==budget:add('BUDGET_EDGE')
        else:add('BUDGET_WITHIN')
        allowed=min(8,int(budget/(10*k))) if k else 8
        if k and allowed<5:add('BUDGET_TOP4')
        elif k and allowed<8:add('BUDGET_RANK')
        fields.update(予算額=round(budget),今回前上限=before,選択後上限=after,選択後回数=k,許容順位=allowed,超過開始順位=allowed+1)
    # Model notifications supplement common support; they never choose or
    # change the criterion/goal checks shared by all support conditions.
    if 'intensities' in rules:
        for name in model_notifications(session,prediction_state(session,player,history,distribution),choice,rules):add(name)
    fields.update(主基準=describe(main),副基準=describe(secondary),主基準の事実=main_fact,副基準の事実=sub_fact,
                  主基準の行動={1:'投資する',0:'投資しない',None:'その情報を確認する'}[action(main)],
                  副基準の行動={1:'投資する',0:'投資しない',None:'その情報を確認する'}[action(secondary)],
                  今回の選択='投資する' if choice else '投資しない',直前人数=x['N'],公開経過=age,
                  今回非投資=round(wealth*1.1),今回成功=round(wealth*1.16),今回失敗=round(wealth))
    texts={row['id']:row['text'] for row in rules['scenes']}
    result=[]
    for name in ids:
        if name not in texts:continue  # Disabled scenes are intentionally absent.
        text=facts.get(name,'')+texts[name]
        if name in ('MODEL_LOW','MODEL_HIGH') and session.get('condition')!='normal':
            text+=' 今回は成功抽選の条件も異なるため、条件に合わせて方針を変えることもできます。'
        for key,value in fields.items():text=text.replace('{'+key+'}',str(value))
        if '{' in text:raise ValueError('支援文の設定に未対応の差し込み項目があります。')
        result.append(dict(id=name,group=GROUPS[name.split('_')[0]],text=text))
    return result,direction
