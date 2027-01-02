"""Use the existing authenticated application over Streamlit component messages."""
import io,json,time
from urllib.parse import urlsplit


def dispatch_message(app,message):
    started=time.perf_counter()
    request_id=message.get('id','') if isinstance(message,dict) else ''
    try:
        if not isinstance(request_id,str) or not 1<=len(request_id)<=100:
            raise ValueError('送信番号を確認してください。')
        path=message.get('path','')
        if not isinstance(path,str) or len(path)>2048:
            raise ValueError('送信先を確認してください。')
        parsed=urlsplit(path)
        if parsed.scheme or parsed.netloc or not parsed.path.startswith('/api/'):
            raise ValueError('送信先を確認してください。')
        token=message.get('token','')
        if not isinstance(token,str) or len(token)>256:
            raise ValueError('認証情報を確認してください。')
        data=message.get('data');raw=b'' if data is None else json.dumps(data).encode('utf-8')
        if len(raw)>8192:raise ValueError('送信サイズが範囲外です。')
        env=dict(REQUEST_METHOD='GET' if data is None else 'POST',PATH_INFO=parsed.path,
          QUERY_STRING=parsed.query,HTTP_HOST='streamlit-bridge.local',CONTENT_TYPE='application/json',
          CONTENT_LENGTH=str(len(raw)),HTTP_AUTHORIZATION='Bearer '+token,
          **{'wsgi.input':io.BytesIO(raw)})
        result=[]
        body=b''.join(app(env,lambda status,headers:result.append((int(status[:3]),dict(headers)))))
        status,headers=result[0];kind=headers['Content-Type']
        value=json.loads(body) if kind.startswith('application/json') else body.decode('utf-8-sig')
        state_paths={'/api/followup/begin','/api/game-summary/next','/api/ready','/api/choice','/api/tentative','/api/confirm','/api/followup/setup','/api/followup/settings','/api/followup/goal','/api/followup/presence','/api/followup/survey-confirm','/api/protocol/start','/api/followup/start','/api/followup/common/start'}
        include_state=(parsed.path in state_paths or parsed.path=='/api/followup/test-reset') and (parsed.path!='/api/followup/presence' or (data or {}).get('pause') or (data or {}).get('resume'))
        if status<400 and isinstance(value,dict) and include_state:
            credentials=value if value.get('token') and value.get('code') else dict(code=(data or {}).get('code'),token=token)
            if credentials.get('code') and credentials.get('token'):
                value['state']=app.engine.view(credentials['code'],credentials['token'])
        return dict(id=request_id,status=status,body=value,content_type=kind,server_duration_ms=round((time.perf_counter()-started)*1000,2))
    except (ValueError,TypeError,KeyError) as error:
        return dict(id=request_id,status=400,body=dict(error=str(error)),content_type='application/json')
