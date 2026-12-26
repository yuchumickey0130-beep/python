"""Load server-side profile material without serving its files to participants."""
import json
import os
from pathlib import Path

HERE=Path(__file__).resolve().parent


def read_support_rules():
    return json.loads((HERE/'support_rules.json').read_text(encoding='utf-8'))


def read_profile_bundle(value=None):
    if value:
        if isinstance(value,str):return json.loads(value)
        return dict(value)
    path=os.environ.get('EXPERIMENT_PROFILE_BUNDLE')
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else None
