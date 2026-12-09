import json,glob,psycopg2,collections,decimal,datetime,sys,os
qs=[]
for t in (1,2,3):
    d=json.load(open(sorted(glob.glob(f'experiments/results/esq_tier{t}_openai*'))[0])); qs+=d['gold_results']
def nv(x):
    if isinstance(x,(int,float,decimal.Decimal)) and not isinstance(x,bool): return round(float(x),4)
    if isinstance(x,(datetime.date,datetime.datetime)): return str(x)
    return x if x is None else str(x)
def norm(rows): return collections.Counter(tuple(nv(x) for x in r) for r in rows)
conns={};eq=0;ne=[]
for g in qs:
    db=g['schema'].lower(); c=conns.setdefault(db, psycopg2.connect(host='127.0.0.1',user='box',password=os.environ.get('PGPASSWORD', ''),dbname=db))
    cur=c.cursor(); cur.execute(g['gold_sql']); rows=cur.fetchall(); c.rollback()
    fr=g['rows']
    if len(fr)<len(rows): rows=rows[:len(fr)]
    (ne.append((g['id'],g['rows'][:2],rows[:2])) if norm(rows)!=norm(fr) else None) or None
    eq+= norm(rows)==norm(fr)
print('content-equal',eq,'of',len(qs)); [print(x) for x in ne[:6]]
