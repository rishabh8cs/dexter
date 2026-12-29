import pytest
from dexter.spark_run import check_rule
from dexter.validator import validate

@pytest.mark.parametrize("sql", [
    "SELECT amount.invalid_field FROM input",
    "SELECT client_name, SUM(amount) FROM input",
    "SELECT client_name, merchant, SUM(amount) FROM input GROUP BY client_name",
    "SELECT amount + txn_date FROM input",
])
def test_spark_says_no(sql):
    assert validate(sql) == []      # passes the safety check
    assert check_rule(sql) != []    # but Spark can't run it

def test_spark_says_yes():
    assert check_rule("SELECT client_name, SUM(amount) AS total FROM input GROUP BY client_name") == []