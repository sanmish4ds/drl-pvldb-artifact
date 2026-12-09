"""OFFLINE gold-dependent diagnostics; never use these to admit a live query.
Rows are bags (duplicates count); canonicalization supports NULL and mixed types.
Ordering/precision is a separate declared benchmark contract, not silently inferred.
"""
from collections import Counter
from dataclasses import dataclass
import json

def bag(rows):
    if rows is None: raise ValueError('missing/error rows are not empty results')
    return Counter(json.dumps(list(r),sort_keys=True,default=str) for r in rows)

def rows_equal(a,b):
    return a is not None and b is not None and bag(a)==bag(b)

@dataclass(frozen=True)
class TrapVerdict:
    tested: bool
    confirmed: bool
    reason: str


def confirm_trap(gold_original,pred_original,distractor_original,
                 gold_perturbed=None,pred_perturbed=None,distractor_perturbed=None):
    if not rows_equal(gold_original,pred_original):
        return TrapVerdict(False,False,'not EX-passing on original instance')
    if not rows_equal(gold_original,distractor_original):
        return TrapVerdict(False,False,'not a witness-equivalent trap on original instance')
    if any(x is None for x in (gold_perturbed,pred_perturbed,distractor_perturbed)):
        return TrapVerdict(False,False,'missing perturbed execution (or execution error)')
    if rows_equal(gold_perturbed,distractor_perturbed):
        return TrapVerdict(False,False,'perturbation does not separate gold and distractor')
    return TrapVerdict(True,rows_equal(pred_perturbed,distractor_perturbed),
                       'confirmed distractor match on separating instance' if rows_equal(pred_perturbed,distractor_perturbed)
                       else 'not confirmed (prediction not distractor)')

def offline_divergence(ex_ok,em_ok,structural_ok):
    return bool(ex_ok and (not em_ok or not structural_ok))

def cross_tab(labels):
    """Input iterable of (offline_alert, TrapVerdict). Report untested separately."""
    c=dict(tp=0,fp=0,tn=0,fn=0,untested=0)
    for alert,v in labels:
        if not v.tested: c['untested']+=1; continue
        c['tp' if alert and v.confirmed else 'fp' if alert else 'fn' if v.confirmed else 'tn']+=1
    c['precision']=c['tp']/(c['tp']+c['fp']) if c['tp']+c['fp'] else None
    c['recall']=c['tp']/(c['tp']+c['fn']) if c['tp']+c['fn'] else None
    return c


# ---------------------------------------------------------------- top-k tie tolerance
def topk_tie_spec(gold_sql, run, dialect='postgres'):
    """If gold is ORDER BY ... LIMIT n whose n-th and (n+1)-th rows tie on the ORDER BY key,
    return {'n', 'required', 'tied'} (bags). `run(sql)` executes read-only and returns rows.
    Returns None when the top-k is deterministic or the key is not recoverable from the output
    (then scoring stays exact). Gold-side, offline-only evaluation contract."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(gold_sql, read=dialect)
    except Exception:
        return None
    if not isinstance(tree, exp.Select):
        return None
    lim, order = tree.args.get('limit'), tree.args.get('order')
    if lim is None or order is None or tree.args.get('offset') is not None:
        return None
    try:
        n = int(lim.expression.name if isinstance(lim, exp.Limit) else lim.name)
    except Exception:
        return None
    outs = [(e.alias_or_name or '').lower() for e in tree.expressions]
    idx = []
    for o in order.expressions:
        e = o.this
        if isinstance(e, exp.Literal) and e.is_int:
            idx.append(int(e.name) - 1)
        elif isinstance(e, exp.Column) and e.name.lower() in outs:
            idx.append(outs.index(e.name.lower()))
        else:
            hit = [i for i, x in enumerate(tree.expressions) if x.unalias() == e]
            if not hit:
                return None
            idx.append(hit[0])
    full_tree = tree.copy()
    full_tree.set('limit', None)
    full = run(full_tree.sql(dialect=dialect))
    if full is None or len(full) <= n:
        return None
    key = lambda r: json.dumps([r[i] for i in idx], default=str)  # noqa: E731
    kb = key(full[n - 1])
    if key(full[n]) != kb:
        return None
    return {'n': n, 'required': bag([r for r in full[:n] if key(r) != kb]),
            'tied': bag([r for r in full if key(r) == kb]), 'n_tied': sum(1 for r in full if key(r) == kb)}


def ex_match(pred, gold, spec=None):
    """Exact bag EX, or (only for gold top-k ties) any valid top-n completion of the tie."""
    if rows_equal(pred, gold):
        return True
    if spec is None or pred is None or len(pred) != spec['n']:
        return False
    p = bag(pred)
    req = spec['required']
    if any(p[k] < v for k, v in req.items()):
        return False
    rest = p - req
    return all(spec['tied'][k] >= v for k, v in rest.items())
