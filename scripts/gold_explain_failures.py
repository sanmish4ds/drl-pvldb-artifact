import sys,json,collections,traceback
sys.path.insert(0,'src')
from drl.suite import load_questions, connector
from drl.admission import execute_readonly
from drl.plan_safety import mysql_scan_nodes
qs=load_questions('mysql'); cf=connector('mysql'); conns={}
out=[]
for q in qs:
    if q.schema not in conns:
        conns[q.schema]=cf(q.schema)
        cur=conns[q.schema].cursor()
        try: cur.execute("SET SESSION explain_json_format_version = 1")
        except Exception: pass
        conns[q.schema].rollback()
    c=conns[q.schema]; stage='explain'
    try:
        rows=execute_readonly(c,q.gold_sql,'mysql',10000,explain=True,check_functions=False)
        stage='parse'
        mysql_scan_nodes(rows[0][0],sql=q.gold_sql)
    except Exception as e:
        try: c.rollback()
        except Exception: pass
        out.append({"qid":q.id,"schema":q.schema,"stage":stage,"err":f"{type(e).__name__}: {e}"[:400],"sql":q.gold_sql})
print(len(out)); print(collections.Counter(o['stage'] for o in out))
json.dump(out,open(sys.argv[1],'w'),indent=1)
