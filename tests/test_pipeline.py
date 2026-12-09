from drl.pipeline import process_candidate
from drl.null_policy import NullPolicy

S={'pipe_orders':['id','amount']}

def test_pipeline_rejects_before_touching_db():
    for sql in ['SELECT 1; DROP TABLE x','WITH d AS (DELETE FROM x RETURNING *) SELECT * FROM d',
                'SELECT o.nonexistent FROM pipe_orders o','SELECT x.id FROM pipe_orders o']:
        r=process_candidate(None,sql,S,{'pipe_orders'})
        assert not r['admitted'] and not r['executed']


def test_live_pipeline_pg(pg):
    c=pg.cursor();c.execute('DROP TABLE IF EXISTS pipe_orders');c.execute('CREATE TABLE pipe_orders(id int primary key, amount int)');
    c.execute('INSERT INTO pipe_orders VALUES (1,10),(2,NULL)');pg.commit()
    r=process_candidate(pg,'SELECT SUM(o.amount) FROM pipe_orders o',S,set(),policy=NullPolicy(sum_result_zero=True))
    assert r['admitted'] and r['executed'] and r['rows']==[(10,)]
    r=process_candidate(pg,'SELECT SUM(o.amount) FROM pipe_orders o',S,{'pipe_orders'})
    assert not r['admitted'] and not r['executed'] and r['plan_verdict']['violations'][0]['relation']=='pipe_orders'
    c.execute('DROP TABLE pipe_orders');pg.commit()


def test_live_pipeline_mysql(my):
    c=my.cursor();c.execute('DROP TABLE IF EXISTS pipe_orders');c.execute('CREATE TABLE pipe_orders(id int primary key, amount int)');
    c.execute('INSERT INTO pipe_orders VALUES (1,10),(2,NULL)');my.commit()
    r=process_candidate(my,'SELECT SUM(o.amount) FROM pipe_orders o',S,set(),dialect='mysql',policy=NullPolicy(sum_result_zero=True))
    assert r['admitted'] and r['executed'] and r['rows']==((10,),)
    r=process_candidate(my,'SELECT SUM(o.amount) FROM pipe_orders o',S,{'pipe_orders'},dialect='mysql')
    assert not r['admitted'] and not r['executed']
    c.execute('DROP TABLE pipe_orders');my.commit()


def test_plan_gate_modes_and_validation(pg):
    from drl.pipeline import process_candidate
    import pytest as _p
    with _p.raises(ValueError):
        process_candidate(pg, "SELECT 1", {}, set(), plan_gate="bogus")
