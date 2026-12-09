"""EX split by question source (519 human-written vs 481 gold-executed bank questions).
Reads frozen scored records only (no model calls). Output: results/ex_by_source.json
"""
import json
from math import comb
SUITE='_import/schemas/questions/verification_suite_1000.json'
src={q['id']:q['verified'] for q in json.load(open(SUITE))['questions']}
def load(f, setup=None):
    out={}
    for l in open(f):
        r=json.loads(l)
        if setup and r['setup']!=setup: continue
        out.setdefault(r['setup'],{})[r['qid']]=r['outcome']=='delivered_correct'
    return out
def mcnemar(b,c):
    n=b+c
    if n==0: return 1.0
    k=min(b,c); p=sum(comb(n,i) for i in range(k+1))/2**n
    return min(1.0,2*p)
runs={
 'claude-sonnet-5-5':{
   'B0':('results/claude/paired_pg_final/records.jsonl','B0'),
   'Oracle':('results/claude/paired_pg_final/records.jsonl','ORACLE'),
   'B2NH@10':('results/claude/k10/paired_pg/records.jsonl','B2NH'),
   'B3NH@10':('results/claude/k10/b3nh_pg/records.jsonl','B3'),
 },
 'qwen2.5-14b':{
   'B0':('results/allowlist_fix/q14/records.jsonl','B0'),
   'B2NH@10':('results/allowlist_fix/q14/records.jsonl','B2NH'),
   'B3NH@10':('results/allowlist_fix/q14/records.jsonl','B3NH'),
 },
 'qwen2.5-7b':{
   'B0':('results/q7/suite/records.jsonl','B0'),
   'B2NH@10':('results/q7/suite/records.jsonl','B2NH'),
   'B3NH@10':('results/q7/suite/records.jsonl','B3NH'),
 },
}
res={}
for m,conds in runs.items():
    data={c:load(f,s)[s] for c,(f,s) in conds.items()}
    for c,v in data.items(): assert len(v)==1000,(m,c,len(v))
    res[m]={}
    for c,v in data.items():
        row={}
        for g in ['all','human','gold_executed']:
            ids=[q for q in v if g=='all' or src[q]==g]
            ex=sum(v[q] for q in ids)/len(ids)
            row[g]={'n':len(ids),'ex':round(100*ex,1)}
            if c!='B0':
                b0=data['B0']; b=sum(v[q] and not b0[q] for q in ids); cc=sum(b0[q] and not v[q] for q in ids)
                row[g].update(delta=round(100*(b-cc)/len(ids),1),cond_only=b,b0_only=cc,p=round(mcnemar(b,cc),4))
        res[m][c]=row
json.dump(res,open('results/ex_by_source.json','w'),indent=1)
for m in res:
    for c,row in res[m].items():
        print(m,c,' | '.join(f"{g}: {r['ex']}"+(f" ({r['delta']:+}, p={r['p']})" if 'delta' in r else '') for g,r in row.items()))
