from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession

SCHEMA = ("txn_id string, account_id string, amount double, currency string, "
          "txn_date date, status string, country string, "
          "client_name string, merchant string, category string")
_spark = None

def spark():
    global _spark
    if _spark is None:
        _spark = (SparkSession.builder.master("local[1]").appName("dexter")
                  .config("spark.ui.enabled", "false").getOrCreate())
        _spark.read.csv("data/transactions.csv", header=True, schema=SCHEMA) \
              .createOrReplaceTempView("input")
    return _spark

def check_rule(sql: str) -> list[str]:
    """Spark plans the rule without running it. Call validate() first."""
    try:
        spark().sql(sql)
    except AnalysisException as e:
        return [f"Spark rejected the rule: {str(e).splitlines()[0][:200]}"]
    return []

def count_rows(sql: str) -> int:
    return spark().sql(sql).count()

def run_rule(sql: str, limit: int = 20) -> list[dict]:
    rows = spark().sql(sql).limit(limit).collect()
    return [{k: str(v) for k, v in r.asDict().items()} for r in rows]

rules = {
    "large_transactions":
        "SELECT * FROM input WHERE amount > 10000",

    "negative_amount":
        "SELECT * FROM input WHERE amount < 0",

    "missing_currency":
        "SELECT * FROM input WHERE currency IS NULL"
}

if __name__ == "__main__":

    for name, sql in rules.items():
        print(f"Running rule: {name}")
        for row in run_rule(sql):
            print(row)
