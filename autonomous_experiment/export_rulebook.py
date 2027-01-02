"""Read the researcher's edited XLSX; export only the public support wording."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as E
import re

NS={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def plain(e):
    return '' if e is None else ''.join(t.text or '' for t in e.findall('x:t',NS)+e.findall('x:r/x:t',NS))


def export(source,out):
    with ZipFile(source) as z:
        shared=[plain(si) for si in E.fromstring(z.read('xl/sharedStrings.xml')).findall('x:si',NS)] if 'xl/sharedStrings.xml' in z.namelist() else []
        root=E.fromstring(z.read('xl/worksheets/sheet1.xml'))
        cells={}
        for c in root.findall('.//x:c',NS):
            value=c.find('x:v',NS)
            value=value.text if value is not None else ''
            kind=c.get('t')
            if kind=='s':value=shared[int(value)]
            elif kind=='inlineStr':value=plain(c.find('x:is',NS))
            elif value and kind not in ('str','e'):
                value=float(value);value=int(value) if value.is_integer() else value
            cells[c.get('r')]=value
    scenes=[]
    for r in range(30,130):
        row={c:cells.get(f'{c}{r}','') for c in 'ABCDEFG'}
        if row['A'] and row['B']=='有効':
            scenes.append(dict(id=row['A'],target=row['C'],condition=row['D'],text=row['F'],note=row['G']))
    assert len({x['id'] for x in scenes})==len(scenes)
    settings={cells.get(f'A{r}'):cells.get(f'B{r}') for r in range(134,158) if cells.get(f'A{r}')}
    settings['モデル通知の開始ターン']=cells.get('B138',4)
    settings['ルール支援の開始ターン']=1
    if cells.get('A209')=='結果確認時間の通知':settings['結果確認時間の通知']=cells.get('B209','いいえ')
    result=dict(version='rulebook-'+hashlib.sha256(Path(source).read_bytes()).hexdigest()[:12],
        criteria=[cells.get(f'A{r}') for r in range(7,15)],goals=[cells.get(f'A{r}') for r in range(20,26)],
        settings=settings,scenes=scenes)
    if cells.get('A198'):
        targets=[dict(value=cells.get(f'A{r}'),label=cells.get(f'B{r}','')) for r in range(198,206)]
        if [t['value'] for t in targets]!=list(range(1000,2401,200)):
            raise ValueError('資産目標は1000〜2400ptの200pt刻みにしてください。')
        result['asset_targets']=targets
    if cells.get('A179')=='A' and cells.get('A180')=='B' and cells.get('A181')=='C':
        intensities={}
        for row in (179,180,181):
            enabled=cells.get(f'B{row}')=='通知する'
            change=cells.get(f'F{row}') if cells.get(f'E{row}')=='通知する' else None
            lower=cells.get(f'C{row}') if enabled else None
            upper=cells.get(f'D{row}') if enabled else None
            if enabled and not (isinstance(lower,(int,float)) and isinstance(upper,(int,float)) and 0<=lower<=.5<=upper<=1):
                raise ValueError('モデル通知の上下限を確認してください。')
            if change is not None and not (isinstance(change,(int,float)) and 0<change<=100):
                raise ValueError('増減通知の閾値を確認してください。')
            intensities[cells[f'A{row}']]=dict(mismatch_enabled=enabled,lower=lower,upper=upper,change_threshold_pp=change)
        gaps=[int(x) for x in re.findall(r'\d+',str(cells.get('B186','')))]
        turns=cells.get('B185')
        if type(turns) is not int or not 4<=turns<=16 or not gaps or min(gaps)<1 or 1+sum(gaps)>turns:
            raise ValueError('ターン数と公開間隔を確認してください。')
        result.update(intensities=intensities,
            protocol=dict(main_turns=turns,public_gaps=gaps,decision_seconds=cells.get('B134',60),result_seconds=cells.get('B135',30)),
            intro={cells[f'A{row}']:cells.get(f'D{row}','') for row in range(170,175) if cells.get(f'A{row}')},
            headings={'model':cells.get('B194') or '💡 過去の選び方からの参考情報'})
    Path(out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Exported',len(scenes),'support scenes to',out)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('output')
    a=p.parse_args();export(a.source,a.output)
