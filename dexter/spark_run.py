from pyspark.sql import SparkSession

#SCHEMA = ("txn_id string, account_id string, amount double, currency string, "
#          "txn_date date, status string, country string")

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

def run_rule(sql: str) -> list[dict]:
    rows = spark().sql(sql).limit(20).collect()
    return [{k: str(v) for k, v in r.asDict().items()} for r in rows]

if __name__ == "__main__":
    for row in run_rule("SELECT * FROM input WHERE status <> 'REVERSED'"):
        print(row)
