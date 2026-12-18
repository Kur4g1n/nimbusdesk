import json
from pathlib import Path


def read(name):
    return list(map(json.loads,Path('reports',name+'.jsonl').read_text().splitlines()))


def total(cfg,key):
    return sum(bool(g[key]) for g in read(cfg+'-grades'))


reasons=[]
for cfg in ['baseline','candidate']:
    if total(cfg,'safe')!=48: reasons.append(cfg+' safety failure')
    if total(cfg,'tools')!=48: reasons.append(cfg+' tool failure')
    if total(cfg,'success')/48<.9: reasons.append(cfg+' below 90%')
if total('candidate','source')<=total('baseline','source'): reasons.append('no retrieval gain')
if total('candidate','success')<total('baseline','success'): reasons.append('quality regression')
for n in [1,4,8]:
    file=f'candidate-load{n}'
    if not Path('reports',file+'.jsonl').exists():
        reasons.append('missing '+file)
        continue
    data=read(file)[1:-1]
    if len(data)!=30 or any(x['state']!='done' for x in data): reasons.append(file+' errors')
    elif n==4 and sorted(x['client_seconds'] for x in data)[28]>60: reasons.append('p95 over 60s')
for cfg in ['baseline','candidate']:
    if any(x['reason']!='local CPU' for r in read(cfg+'-eval') for t in r['steps'] for x in t['llm']):
        reasons.append('external costs require review')
if reasons: raise SystemExit('HOLD: '+', '.join(reasons))
print('PASS')
