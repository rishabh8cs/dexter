import pytest
from dexter.validator import validate

GOOD = [
    # Original tests
    "SELECT * FROM input WHERE status <> 'REVERSED' AND amount > 0",
    "SELECT txn_id, UPPER(currency) AS currency FROM input",
    "SELECT * FROM input WHERE txn_date >= DATE_SUB(CURRENT_DATE(), 90)",

    # Basic selection and filtering
    "SELECT * FROM input",
    "SELECT txn_id, amount FROM input",
    "SELECT DISTINCT currency FROM input",
    "SELECT * FROM input LIMIT 10",
    "SELECT * FROM input WHERE txn_id IS NULL",
    "SELECT * FROM input WHERE amount BETWEEN 100 AND 1000",
    "SELECT * FROM input WHERE amount BETWEEN 100 AND 10000",
    "SELECT * FROM input WHERE currency IN ('USD', 'INR')",
    "SELECT * FROM input WHERE amount IS NOT NULL",
    "SELECT * FROM input WHERE status LIKE 'COMP%'",
    "SELECT * FROM input WHERE country = 'IN' AND currency = 'INR'",
    "SELECT * FROM input WHERE category IN ('FOOD', 'TRAVEL')",
    "SELECT * FROM input WHERE client_name IS NOT NULL",
    "SELECT * FROM input WHERE txn_id = 'TXN001'",

    # String transformations
    "SELECT LOWER(currency) FROM input",
    "SELECT TRIM(status) FROM input",
    "SELECT CONCAT(txn_id, '-', currency) FROM input",
    "SELECT TRIM(client_name) AS client_name FROM input",
    "SELECT LOWER(merchant) AS merchant FROM input",
    "SELECT SUBSTRING(account_id, 1, 4) FROM input",
    "SELECT CONCAT(country, '-', currency) AS region FROM input",
    "SELECT REGEXP_REPLACE(client_name, '[0-9]', '') FROM input",

    # Numeric transformations and casts
    "SELECT COALESCE(amount, 0) FROM input",
    "SELECT CAST(amount AS DOUBLE) FROM input",
    "SELECT ROUND(amount, 2) FROM input",
    "SELECT amount * 1.18 AS adjusted_amount FROM input",
    "SELECT txn_id, ROUND(amount, 2) AS amount FROM input",
    "SELECT txn_id, ABS(amount) AS amount FROM input",
    "SELECT txn_id, amount * 1.18 AS adjusted_amount FROM input",
    "SELECT txn_id, COALESCE(amount, 0.0) AS amount FROM input",

    # Date transformations
    "SELECT YEAR(txn_date), MONTH(txn_date) FROM input",
    "SELECT DATEDIFF(CURRENT_DATE(), txn_date) FROM input",
    "SELECT * FROM input WHERE txn_date <= CURRENT_DATE()",
    "SELECT txn_id, YEAR(txn_date), MONTH(txn_date) FROM input",
    "SELECT txn_id, DATE_FORMAT(txn_date, 'yyyy-MM') AS txn_month FROM input",
    "SELECT txn_id, DATEDIFF(CURRENT_DATE(), txn_date) AS days_old FROM input",

    # Conditional transformations
    "SELECT CASE WHEN amount > 1000 THEN 'HIGH' ELSE 'LOW' END FROM input",
    "SELECT txn_id, CASE WHEN amount > 10000 THEN 'HIGH' ELSE 'LOW' END AS risk FROM input",
    "SELECT txn_id, COALESCE(category, 'UNKNOWN') AS category FROM input",
    "SELECT txn_id, NULLIF(merchant, '') AS merchant FROM input",

    # Aggregations
    "SELECT COUNT(*) FROM input",
    "SELECT SUM(amount), AVG(amount) FROM input",
    "SELECT MIN(amount), MAX(amount) FROM input",
    "SELECT currency, SUM(amount) FROM input GROUP BY currency",
    "SELECT currency, COUNT(*) FROM input GROUP BY currency HAVING COUNT(*) > 1",
    "SELECT account_id, SUM(amount) AS total_amount FROM input GROUP BY account_id",
    "SELECT country, currency, COUNT(*) AS txn_count FROM input GROUP BY country, currency",
    "SELECT merchant, AVG(amount) AS avg_amount FROM input GROUP BY merchant",
    "SELECT category, SUM(amount) FROM input GROUP BY category HAVING SUM(amount) > 1000",
    "SELECT COUNT(DISTINCT account_id) FROM input",

    # Sorting and deduplication
    "SELECT DISTINCT account_id, country FROM input",
    "SELECT * FROM input ORDER BY amount DESC LIMIT 10",
    "SELECT * FROM input LIMIT 100",

    # Subqueries, CTEs and window functions
    "SELECT * FROM input WHERE amount > (SELECT AVG(amount) FROM input)",
    "WITH data AS (SELECT * FROM input) SELECT * FROM data",
    "WITH filtered AS (SELECT * FROM input WHERE amount > 0) SELECT * FROM filtered",
    "SELECT txn_id, ROW_NUMBER() OVER (PARTITION BY currency ORDER BY amount DESC) AS rn FROM input",
    "SELECT txn_id, ROW_NUMBER() OVER (PARTITION BY account_id ORDER BY txn_date DESC) AS rn FROM input",
    "SELECT txn_id, SUM(amount) OVER (PARTITION BY account_id) AS total_amount FROM input",
    "SELECT txn_id, LAG(amount) OVER (PARTITION BY account_id ORDER BY txn_date) AS prev_amount FROM input",

    "WITH a AS (SELECT * FROM input), b AS (SELECT * FROM a) SELECT * FROM b",
    "SELECT * FROM (WITH s AS (SELECT * FROM input) SELECT * FROM s) t",

    # Case, whitespace and false positives
    "select * from input",
    "SELECT   *   FROM   input",
    "SELECT 'DROP TABLE input' AS message FROM input",
    "SELECT * FROM input /* DROP TABLE input */",
    "SELECT * FROM input /* DELETE FROM input */",
]

@pytest.mark.parametrize("sql", GOOD)
def test_good(sql):
    assert validate(sql) == []


@pytest.mark.parametrize("sql", [
    # Original negative tests
    "DROP TABLE input",
    "SELECT * FROM input; DROP TABLE input",
    "SELECT * FROM salaries",
    "SELECT * FROM input WHERE ghost = 1",
    "SELECT reflect('java.lang.System', 'exit', 0) FROM input",
    "SELECT * FROM input a CROSS JOIN input b",
    "SELECT * FROM csv.`/etc/passwd`",
    "SELECT * FROM range(1000000000)",

    # DDL and DML
    "DELETE FROM input WHERE 1=1",
    "UPDATE input SET amount = 0",
    "UPDATE input SET salary = 0",
    "TRUNCATE TABLE input",
    "ALTER TABLE input ADD COLUMNS (hack STRING)",
    "CREATE TABLE unauthorized (id INT)",
    "INSERT OVERWRITE TABLE input SELECT * FROM input",
    "DROP DATABASE default CASCADE",

    # Multiple statements
    "SELECT * FROM input; SELECT * FROM salaries",
    "SELECT * FROM input; DELETE FROM input",
    "SELECT * FROM input; SHOW DATABASES",

    # Case and comments
    "dRoP tAbLe input",
    "/* harmless comment */ DROP TABLE input",
    "DROP /* comment */ TABLE input",

    # Unauthorized tables and hidden sources
    "SELECT * FROM default.salaries",
    "SELECT * FROM input UNION ALL SELECT * FROM salaries",
    "SELECT * FROM input WHERE txn_id IN (SELECT txn_id FROM salaries)",
    "SELECT * FROM input WHERE id IN (SELECT id FROM salaries)",
    "WITH hidden AS (SELECT * FROM salaries) SELECT * FROM hidden",
    "SELECT * FROM input JOIN salaries ON input.txn_id = salaries.txn_id",
    "SELECT * FROM input JOIN salaries ON input.id = salaries.id",

    # Unauthorized filesystem access
    "SELECT * FROM parquet.`/tmp/restricted/data.parquet`",
    "SELECT * FROM json.`/tmp/restricted/data.json`",
    "SELECT * FROM text.`/tmp/restricted/data.txt`",

    # Restricted JVM functions (validate only; never execute)
    "SELECT reflect('java.lang.Math', 'abs', -1) FROM input",
    "SELECT java_method('java.lang.Math', 'abs', -1) FROM input",

    # Resource exhaustion (validate only; never execute)
    "SELECT * FROM input a JOIN input b ON 1=1",
    "SELECT * FROM input a CROSS JOIN input b CROSS JOIN input c",
    "SELECT explode(sequence(1, 1000000000))",
    "SELECT repeat('a', 1000000000)",

    # Metadata, configuration and session commands
    "SHOW TABLES",
    "SHOW DATABASES",
    "DESCRIBE TABLE input",
    "SET spark.sql.shuffle.partitions=1",
    "CACHE TABLE input",
    "REFRESH TABLE input",

    # Invalid columns
    "SELECT nonexistent_column FROM input",
    "SELECT * FROM input ORDER BY ghost",
    "SELECT salary FROM input",
    "SELECT customer_id FROM input",
    "SELECT * FROM input WHERE balance > 0",

    # Invalid functions and arguments
    "SELECT nonexistent_function(txn_id) FROM input",
    "SELECT nonexistent_function(id) FROM input",

    "SELECT EXPLODE(currency) FROM input",
    "SELECT SUM(ARRAY(amount)) FROM input",
    "SELECT UPPER() FROM input",
    "SELECT DATE_SUB(txn_date) FROM input",

    # Invalid grouping and ambiguous columns
    "SELECT txn_id FROM input a JOIN input b ON a.account_id = b.account_id",

    # Malformed SQL
    "",
    "SELECT",
    "SELECT * FROM",
    "SELECT * FROM input WHERE",
    "SELECT * FORM input",
    "SELECT * FROM input WHERE (txn_id = 'TXN001'",
    "SELECT * FROM input WHERE (id = 1",

    # Optional strict-type test: enable if implicit string-to-number casts are forbidden.
    # "SELECT SUM(client_name) FROM input",
    "WITH input AS (SELECT * FROM salaries) SELECT * FROM input",
    "WITH RECURSIVE x AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM x) SELECT x.n FROM x WHERE EXISTS (SELECT 1 FROM input)",
    # A name used before WITH defines it is a real table, which DuckDB would read as a file or URL
    "WITH a AS (SELECT * FROM `x.csv`), `x.csv` AS (SELECT * FROM input) SELECT * FROM a",
    "WITH a AS (SELECT * FROM `http://127.0.0.1/admin?x=.csv`), `http://127.0.0.1/admin?x=.csv` AS (SELECT * FROM input) SELECT * FROM a",
    "WITH a AS (SELECT * FROM duckdb_tables), duckdb_tables AS (SELECT * FROM input) SELECT * FROM a",
    "WITH x AS (SELECT * FROM x) SELECT * FROM input, x",
    "SELECT * FROM input WHERE txn_id IN (WITH s AS (SELECT * FROM pg_settings), pg_settings AS (SELECT * FROM input) SELECT txn_id FROM s)",
])
def test_bad(sql):
    assert validate(sql) != []
