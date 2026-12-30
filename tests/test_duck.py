"""The hosted engine: locked DuckDB in a short-lived process, with the same answers as Spark."""
import pytest

from dexter import duck_run as duck
from tests.test_validator import GOOD


def test_preview_and_count():
    assert len(duck.run_rule("SELECT txn_id FROM input", limit=3)) == 3
    assert duck.count_rows("SELECT txn_id FROM input") == 20
    assert duck.count_rows("SELECT txn_id FROM input LIMIT 5") == 5


def test_check_reports_what_the_engine_rejects():
    assert duck.check_rule("SELECT amount FROM input") == []
    assert duck.check_rule("SELECT client_name, SUM(amount) FROM input") != []


# These skip validate() on purpose: the engine must hold even if the checker has a hole.
@pytest.mark.parametrize("sql", [
    "SELECT * FROM 'requirements.txt'",
    "SELECT * FROM read_text('/etc/hosts')",
    "SELECT * FROM 'https://example.com/x.csv'",
    "COPY input TO 'leak.csv'",
    "SET enable_external_access = true",
    "INSTALL httpfs",
])
def test_engine_has_no_outside_access(sql):
    with pytest.raises(duck.QueryError):
        duck.run_duck(sql, limit=3)


def test_query_process_gets_no_secrets(monkeypatch):
    seen = {}
    real = duck.subprocess.run

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(duck.subprocess, "run", spy)
    duck.count_rows("SELECT txn_id FROM input")
    assert seen["env"] == {}


def test_endless_query_is_stopped():
    with pytest.raises(duck.QueryError):
        duck.run_duck("WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT max(n) FROM r",
                      limit=1, timeout=3)


@pytest.mark.parametrize("sql", [
    "SELECT repeat(merchant, 1000000) FROM input",
    "SELECT repeat('a', 2000000000) FROM input",
])
def test_huge_output_is_refused(sql):
    with pytest.raises(duck.QueryError):
        duck.run_duck(sql, limit=20)


@pytest.mark.parametrize("sql", GOOD)
def test_same_rows_as_spark(sql):
    from dexter import spark_run as spark
    if spark.check_rule(sql):
        pytest.skip("Spark rejects it too")
    assert duck.check_rule(sql) == []
    assert duck.count_rows(sql) == spark.count_rows(sql)
    values = lambda rows: sorted(tuple(r.values()) for r in rows)
    assert values(duck.run_rule(sql, limit=1000)) == values(spark.run_rule(sql, limit=1000))


# Each allowed function, where the two engines are most likely to differ.
@pytest.mark.parametrize("select", [
    "INITCAP(client_name)", "INITCAP('mcDONALD o''brien x-ray')", "UPPER(merchant)", "LENGTH(merchant)",
    "CONCAT(merchant, currency)", "CONCAT_WS('-', currency, category)", "SUBSTRING(merchant, 2, 3)",
    "LEFT(merchant, 4)", "RIGHT(merchant, 4)", "REPLACE(merchant, 'a', 'o')",
    "REGEXP_REPLACE(merchant, '[aeiou]', '_')", "REGEXP_LIKE(merchant, '^C')",
    "ABS(amount)", "ROUND(amount, 1)", "ROUND(amount)", "CEIL(amount)", "FLOOR(amount)",
    "GREATEST(amount, 100)", "LEAST(amount, 100)", "amount / 3", "amount * 1.18", "amount / NULLIF(amount, 75.25)",
    "CAST(amount AS INT)", "CAST(CEIL(amount) / 3 AS BIGINT)", "FLOOR(CEIL(amount) / 7)", "INITCAP(TRIM(UPPER(merchant)))",
    "DATE_SUB(DATE_ADD(txn_date, 40), 3)", "CAST(amount AS STRING)", "TRY_CAST(merchant AS INT)", "CAST(txn_date AS STRING)",
    "IF(amount > 0, 'in', 'out')", "COALESCE(currency, 'none')", "NULLIF(currency, 'USD')",
    "YEAR(txn_date)", "QUARTER(txn_date)", "MONTH(txn_date)", "DAY(txn_date)",
    "DATEDIFF(DATE '2026-12-31', txn_date)", "DATE_SUB(txn_date, 30)", "DATE_ADD(txn_date, 30)",
    "ADD_MONTHS(txn_date, 2)", "LAST_DAY(txn_date)", "DATE_TRUNC('MONTH', txn_date)",
    "DATE_FORMAT(txn_date, 'yyyy-MM-dd')", "DATE_FORMAT(txn_date, 'MMM yyyy')",
    "COUNT(*) OVER ()", "SUM(amount) OVER (PARTITION BY account_id)",
    "AVG(amount) OVER (PARTITION BY currency)", "RANK() OVER (ORDER BY currency)",
    "DENSE_RANK() OVER (ORDER BY country)", "LAG(amount) OVER (ORDER BY txn_id)",
    "LEAD(amount) OVER (ORDER BY txn_id)",
])
def test_same_values_as_spark(select):
    test_same_rows_as_spark(f"SELECT txn_id, {select} AS v FROM input")
