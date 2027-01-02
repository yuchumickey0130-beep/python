"""Google Forms links only; questionnaire answers are never collected here."""
import json
import re
from pathlib import Path
from urllib.parse import urlencode,urlsplit,urlunsplit


def load_config():
    return json.loads(Path(__file__).with_name('external_forms.json').read_text(encoding='utf-8'))


def prefilled_link(config,kind,participant,game,session):
    form=config.get(kind,{})
    variants=form.get('games')
    if variants is not None:
        form=variants.get(str(game),{})
    url=form.get('url','')
    if not url:return None
    parsed=urlsplit(url)
    if (parsed.scheme!='https' or parsed.hostname!='docs.google.com' or parsed.username or
        parsed.password or parsed.port not in (None,443) or not parsed.path.startswith('/forms/') or
        not parsed.path.endswith('/viewform')):
        return None
    required=['participant_field','session_field']+(['game_field'] if kind=='post_game' else [])
    if any(not re.fullmatch(r'entry\.\d+',form.get(key,'')) for key in required):return None
    fields={'participant_field':participant,'game_field':str(game),'session_field':session}
    # A pasted prefilled URL may contain ratings or attention-check answers.
    # Start fresh and fill only the researcher-approved linking fields below.
    values={'usp':'pp_url'}
    for name,value in fields.items():
        key=form.get(name,'')
        if key:
            if not re.fullmatch(r'entry\.\d+',key):return None
            values[key]=value
    return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,urlencode(values),''))
