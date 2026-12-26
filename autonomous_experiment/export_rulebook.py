"""Read the researcher's edited XLSX; export only the public support wording."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as E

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
    result=dict(version='rulebook-'+hashlib.sha256(Path(source).read_bytes()).hexdigest()[:12],
        criteria=[cells.get(f'A{r}') for r in range(7,15)],goals=[cells.get(f'A{r}') for r in range(20,26)],
        settings=settings,scenes=scenes)
    Path(out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Exported',len(scenes),'support scenes to',out)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('output')
    a=p.parse_args();export(a.source,a.output)
