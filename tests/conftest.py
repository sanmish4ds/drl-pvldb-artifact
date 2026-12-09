import os, pytest

@pytest.fixture(scope="session")
def pg():
    psycopg2 = pytest.importorskip("psycopg2")
    try:
        c = psycopg2.connect(dbname=os.environ.get("DRL_PG_DB", "drl_test"))
    except Exception as e:
        pytest.skip(f"no local postgres: {e}")
    yield c
    c.close()

@pytest.fixture(scope="session")
def my():
    pymysql = pytest.importorskip("pymysql")
    try:
        c = pymysql.connect(host="localhost", user="box", password=os.environ.get("MYSQL_PASSWORD", ""),
                            database="drl_test", unix_socket="/run/mysqld/mysqld.sock")
    except Exception as e:
        pytest.skip(f"no local mysql/mariadb: {e}")
    yield c
    c.close()

def run(conn, sql, setup=()):
    cur = conn.cursor()
    try:
        for s in setup:
            cur.execute(s)
        cur.execute(sql)
        return cur.fetchall()
    finally:
        conn.rollback()
        cur.close()
