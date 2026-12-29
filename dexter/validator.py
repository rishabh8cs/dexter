import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify

COLUMNS = {"txn_id": "string", "account_id": "string", "amount": "double",
           "currency": "string", "txn_date": "date", "status": "string", "country": "string",
           "client_name": "string", "merchant": "string", "category": "string"}
# These are sqlglot's own names, which can differ from Spark's. For example, DATE_FORMAT
# becomes TIME_TO_STR and TIME_STR_TO_TIME, and DATE_TRUNC becomes TIMESTAMP_TRUNC.
ALLOWED = {
    # text
    "UPPER", "LOWER", "TRIM", "INITCAP", "LENGTH", "CONCAT", "CONCAT_WS", "SUBSTRING", "LEFT", "RIGHT",
    "REPLACE", "REGEXP_REPLACE", "REGEXP_LIKE",
    # numbers, types and missing values
    "ABS", "ROUND", "CEIL", "FLOOR", "GREATEST", "LEAST", "CAST", "TRY_CAST", "CASE", "IF", "COALESCE", "NULLIF",
    # dates
    "CURRENT_DATE", "TS_OR_DS_ADD", "TS_OR_DS_TO_DATE", "YEAR", "QUARTER", "MONTH", "DAY", "DATEDIFF",
    "ADD_MONTHS", "LAST_DAY", "TIMESTAMP_TRUNC", "TIME_TO_STR", "TIME_STR_TO_TIME",
    # totals and window functions
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD",
}

def validate(sql: str) -> list[str]:
    """Returns a list of problems. An empty list means the rule is safe, but Spark may still reject it."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="spark") if s]
    except sqlglot.errors.SqlglotError as e:
        return [f"Not valid Spark SQL: {str(e)[:150]}"]
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return ["Exactly one SELECT statement is allowed."]
    tree, errors = statements[0], []
    ctes = {("", c.alias) for c in tree.ctes}   # names made by WITH at the start of this query
    tables = {(t.db, t.name) for t in tree.find_all(exp.Table)} - ctes
    if tables != {("", "input")}:          # t.db catches Spark's csv.`/some/file` trick
        errors.append("Read only from the view `input`.")
    if tree.find(exp.Join) or tree.find(exp.Lateral):
        errors.append("Joins are not allowed.")
    if any(w.args.get("recursive") for w in tree.find_all(exp.With)):   # could run forever
        errors.append("WITH RECURSIVE is not allowed.")
    for f in tree.find_all(exp.Func):
        if isinstance(f, exp.Connector):   # AND / OR
            continue
        name = f.name.upper() if isinstance(f, exp.Anonymous) else f.sql_name()
        if name not in ALLOWED:
            errors.append(f"Function {name} is not allowed.")
    if not errors:
        try:
            qualify(tree.copy(), schema={"input": COLUMNS}, dialect="spark")
        except sqlglot.errors.SqlglotError as e:
            errors.append(f"Unknown column: {str(e)[:150]}")
    return errors