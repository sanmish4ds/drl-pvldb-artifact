"""Corrected request-path integration (no LLM calls): admit -> type -> optional
policy rewrite -> re-admit -> EXPLAIN -> gate -> execute under DB READ ONLY.
This is a replacement API for the unsafe legacy `SchemaDB.execute`, not a monkeypatch.
The experiment runner must call this API and log each decision, not the legacy one.
"""
from dataclasses import asdict
from .admission import validate_readonly, execute_readonly
from .rast import check_typing
from .null_policy import apply_null_safeguards, NullPolicy
from .plan_safety import plan_safety_compliant


def process_candidate(conn, sql, schema, hot_tables, dialect='postgres',
                      policy=NullPolicy(), timeout_ms=5000, execute=True,
                      plan_gate="enforce", min_est_rows=None):
    if plan_gate not in ('enforce', 'advisory', 'off'):
        raise ValueError('plan_gate must be enforce, advisory, or off')
    result={'input_sql':sql,'admitted':False,'executed':False,'rows':None,'reason':None}
    a=validate_readonly(sql,dialect)
    if not a.admitted:
        result['reason']=a.reason; return result
    text=a.text
    t=check_typing(text,schema,dialect)
    result['typing']=asdict(t)
    if not t.ok:
        result['reason']='T1/T2 typing rejected: '+'; '.join((t.t1_errors+t.t2_errors+([t.parse_error] if t.parse_error else []))[:5]); return result
    try:
        rewritten=apply_null_safeguards(text,dialect,policy)
    except Exception as e:
        result['reason']=f'rewrite failure: {type(e).__name__}: {e}'
        result['rewrite_failure']=True
        return result
    rewrite_applied = rewritten != text
    a=validate_readonly(rewritten,dialect)
    if not a.admitted:
        result['reason']='rewrite admission failed: '+a.reason; return result
    # Execute the model's own text unless a policy rewrite was explicitly applied.
    exec_sql = a.text if rewrite_applied else text
    result['sql']=exec_sql
    result['executed_sql_source']='rewrite' if rewrite_applied else 'model'
    try:
        rows=execute_readonly(conn,exec_sql,dialect,timeout_ms,explain=True) if plan_gate != 'off' else [(None,)]
        if len(rows)!=1 or not rows[0]:
            result['reason']='unexpected EXPLAIN shape'; return result
        plan=rows[0][0]
        v=plan_safety_compliant(plan,dialect,hot_tables,sql=exec_sql,min_est_rows=min_est_rows)
        result['plan']=plan;result['plan_verdict']=asdict(v)
        if plan_gate == 'enforce' and (not v.checked or not v.safe):
            result['reason']='plan unchecked or unsafe'; return result
        result['admitted']=True
        if execute:
            result['rows']=execute_readonly(conn,exec_sql,dialect,timeout_ms)
            result['executed']=True
        result['reason']='admitted'
    except Exception as e:
        result['reason']=f'DB error: {type(e).__name__}: {e}'
    return result
