"""Explicit opt-in aggregate policies; never infer intended NULL semantics from SQL.
Default is identity. SUM empty/all-NULL -> zero is a policy CHANGE, not equivalence.
No inner-argument COALESCE: in particular AVG ignores NULLs unless separately requested.
"""
from dataclasses import dataclass
import sqlglot
from sqlglot import exp

@dataclass(frozen=True)
class NullPolicy:
    sum_result_zero: bool = False
    avg_result_zero: bool = False
    avg_null_inputs_zero: bool = False


def apply_null_safeguards(sql: str, dialect='postgres', policy=NullPolicy()) -> str:
    trees=sqlglot.parse(sql,read=dialect)
    if len(trees)!=1 or trees[0] is None:
        raise ValueError('exactly one statement required')
    if not any((policy.sum_result_zero, policy.avg_result_zero, policy.avg_null_inputs_zero)):
        return sql   # identity policy: submit the admitted SQL text unchanged
    tree=trees[0]
    for n in list(tree.find_all(exp.AggFunc)):
        if n.find_ancestor(exp.Window):
            continue   # avoid changing window/FILTER syntax without a separate policy
        if isinstance(n.parent,(exp.Coalesce,exp.Filter)):
            continue
        wrap=(isinstance(n,exp.Sum) and policy.sum_result_zero) or (isinstance(n,exp.Avg) and policy.avg_result_zero)
        if isinstance(n,exp.Avg) and policy.avg_null_inputs_zero:
            if isinstance(n.this,exp.Distinct):
                raise ValueError('AVG DISTINCT inner-NULL policy unsupported')
            n.set('this',exp.Coalesce(this=n.this.copy(),expressions=[exp.Literal.number(0)]))
        if wrap:
            n.replace(exp.Coalesce(this=n.copy(),expressions=[exp.Literal.number(0)]))
    return tree.sql(dialect=dialect)
