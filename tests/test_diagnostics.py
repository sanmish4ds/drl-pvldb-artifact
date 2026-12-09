import pytest
from drl.diagnostics import confirm_trap, offline_divergence, cross_tab, rows_equal, TrapVerdict

G = [(1,), (2,)]

def test_legacy_criterion_a_was_degenerate():
    """Legacy: confirmed iff pred(D) == distractor(D), for EX-passing preds (pred(D)==gold(D)).
    That holds exactly when gold(D)==distractor(D), i.e. when D cannot tell them apart,
    so EVERY EX-passer on a trap item was 'confirmed', whatever its SQL."""
    legacy = lambda pred, dist: pred == dist
    assert legacy(G, G)                 # a genuinely correct query would be 'confirmed'
    v = confirm_trap(G, G, G)           # new: same inputs, no separating instance -> untested
    assert not v.tested and not v.confirmed

def test_confirmed_only_on_separating_perturbation():
    v = confirm_trap(G, G, G, gold_perturbed=[(1,)], pred_perturbed=[(1,), (2,)], distractor_perturbed=[(1,), (2,)])
    assert v.tested and v.confirmed

def test_correct_prediction_cleared_on_separating_perturbation():
    v = confirm_trap(G, G, G, gold_perturbed=[(1,)], pred_perturbed=[(1,)], distractor_perturbed=[(1,), (2,)])
    assert v.tested and not v.confirmed

def test_non_separating_perturbation_is_untested():
    v = confirm_trap(G, G, G, gold_perturbed=[(5,)], pred_perturbed=[(5,)], distractor_perturbed=[(5,)])
    assert not v.tested

def test_non_ex_passing_is_not_a_candidate():
    assert not confirm_trap(G, [(9,)], G).tested

def test_execution_error_is_not_empty_result():
    v = confirm_trap(G, G, G, gold_perturbed=[], pred_perturbed=None, distractor_perturbed=[(1,)])
    assert not v.tested and "missing" in v.reason
    with pytest.raises(ValueError):
        from drl.diagnostics import bag; bag(None)

def test_bag_semantics_duplicates_and_nulls():
    assert not rows_equal([(1,), (1,)], [(1,)])
    assert rows_equal([(None, 1), (2, "a")], [(2, "a"), (None, 1)])
    assert not rows_equal([(None,)], [])

def test_offline_divergence_is_separate_from_admission():
    import inspect, drl.diagnostics as d, drl.admission as a
    assert "plan" not in inspect.signature(offline_divergence).parameters   # no PSC term mixed in
    assert "diagnostics" not in inspect.getsource(a)                        # online path never imports gold-based labels
    assert offline_divergence(True, False, True) and not offline_divergence(False, False, False)

def test_cross_tab_excludes_untested_from_precision_recall():
    T = lambda t, c: TrapVerdict(t, c, "")
    c = cross_tab([(True, T(True, True)), (True, T(True, False)), (False, T(True, True)),
                   (False, T(True, False)), (True, T(False, False))])
    assert (c["tp"], c["fp"], c["fn"], c["tn"], c["untested"]) == (1, 1, 1, 1, 1)
    assert c["precision"] == 0.5 and c["recall"] == 0.5


def test_topk_tie_tolerant_ex():
    from drl.diagnostics import topk_tie_spec, ex_match
    data = [("a", 5), ("b", 4), ("c", 3), ("d", 3), ("e", 1)]
    def run(sql):
        assert "LIMIT" not in sql.upper()
        return sorted(data, key=lambda r: -r[1])
    spec = topk_tie_spec("SELECT name, v FROM t ORDER BY v DESC LIMIT 3", run)
    assert spec and spec["n"] == 3 and spec["n_tied"] == 2
    gold = [("a", 5), ("b", 4), ("c", 3)]
    assert ex_match([("a", 5), ("b", 4), ("d", 3)], gold, spec)      # other valid completion
    assert not ex_match([("a", 5), ("b", 4), ("d", 3)], gold, None)  # exact without spec
    assert not ex_match([("a", 5), ("c", 3), ("d", 3)], gold, spec)  # missing a required row
    assert not ex_match([("a", 5), ("b", 4)], gold, spec)
    assert topk_tie_spec("SELECT name, v FROM t ORDER BY v DESC LIMIT 2", run) is None   # no boundary tie


def test_execute_submitted_text_not_regenerated(pg):
    from drl.admission import validate_readonly, execute_readonly
    from drl.pipeline import process_candidate
    sql = "select 1 as x ;"
    a = validate_readonly(sql)
    assert a.text == "select 1 as x" and a.sql != a.text
    assert execute_readonly(pg, sql) == [(1,)]
    r = process_candidate(pg, "SELECT 1 AS x", {}, set(), plan_gate="advisory")
    assert r["executed_sql_source"] == "model" and r["sql"] == "SELECT 1 AS x"
