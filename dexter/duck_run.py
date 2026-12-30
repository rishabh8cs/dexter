"""The preview engine for the hosted demo, where Spark does not fit. Same functions as spark_run.py."""
import json, os, subprocess, sys, threading
from pathlib import Path

import sqlglot
from sqlglot import exp

from dexter.validator import SparkSQL

CHILD = str(Path(__file__).with_name("duck_child.py"))
DATA = Path(__file__).parent.parent / "data" / "transactions.csv"
_one_at_a_time = threading.Lock()     # two query processes at once would not fit in 512 MB


class QueryError(Exception):
    pass


def run_duck(sql: str, limit: int, timeout: int | None = None) -> list[dict]:
    """Runs DuckDB SQL as it is. Call validate() first and use the three functions below."""
    timeout = timeout or int(os.getenv("QUERY_SECONDS", "15"))
    job = json.dumps({"sql": sql, "limit": limit, "csv": str(DATA), "timeout": timeout})
    with _one_at_a_time:
        try:
            done = subprocess.run([sys.executable, "-I", CHILD], input=job, capture_output=True,
                                  text=True, timeout=timeout, env={})
        except subprocess.TimeoutExpired:
            raise QueryError("The rule took too long.")
    if done.returncode != 0:
        raise QueryError("The rule used too much memory or time.")
    out = json.loads(done.stdout)
    if "error" in out:
        raise QueryError(out["error"])
    return out["rows"]


def _like_spark(node):
    """Rewrites the few functions where a plain translation gives a different answer than Spark."""
    if isinstance(node, exp.Cast) and node.to.this in exp.DataType.INTEGER_TYPES:
        double = type(node)(this=node.this.copy(), to=exp.DataType.build("double"))   # keeps TRY_CAST a TRY_CAST
        # Spark cuts 9999.99 to 9999, DuckDB rounds it
        node.set("this", exp.Anonymous(this="TRUNC", expressions=[double]))
    elif isinstance(node, (exp.Ceil, exp.Floor)):
        return exp.cast(node, "bigint")
    elif isinstance(node, (exp.TsOrDsAdd, exp.DateAdd, exp.DateSub, exp.AddMonths)):
        return exp.cast(node, "date")                       # DuckDB would add a time of day
    elif isinstance(node, exp.Initcap):
        return exp.Anonymous(this="spark_initcap", expressions=[node.this])   # defined in duck_child.py
    return node


def to_duck(sql: str) -> str:
    tree = sqlglot.parse_one(sql, read=SparkSQL)
    for node in reversed(list(tree.walk())):                # children first, so nested calls are all rewritten
        new = _like_spark(node)
        if new is not node:
            parent, key, index = node.parent, node.arg_key, node.index
            if parent is None:
                tree = new
            else:
                parent.set(key, new, index)
    return tree.sql(dialect="duckdb")


def check_rule(sql: str) -> list[str]:
    """DuckDB binds the rule without running it. Call validate() first."""
    try:
        run_duck(f"PREPARE rule AS {to_duck(sql)}", limit=1)
    except (QueryError, sqlglot.errors.SqlglotError) as e:
        return [f"The engine rejected the rule: {str(e).splitlines()[0][:200]}"]
    return []


def count_rows(sql: str) -> int:
    return int(run_duck(f"SELECT COUNT(*) AS n FROM ({to_duck(sql)}) AS t", limit=1)[0]["n"])


def run_rule(sql: str, limit: int = 20) -> list[dict]:
    return run_duck(f"SELECT * FROM ({to_duck(sql)}) AS t LIMIT {int(limit)}", limit=limit)
