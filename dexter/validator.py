import sqlglot
from sqlglot import exp
from sqlglot.dialects.spark import Spark
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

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

class SparkSQL(Spark):
    """sqlglot reads 'O''Brien' as two strings joined together (OBrien). The engine reads one quote."""
    class Tokenizer(Spark.Tokenizer):
        STRING_ESCAPES = ["\\", "'"]

def real_tables(tree) -> set[tuple[str, str, str]]:
    """Every name the rule reads that is not an earlier WITH name. An engine looks these up outside the query,
    and DuckDB treats an unknown one as a file or URL. So a name used before WITH defines it counts here."""
    from_with = {id(node) for scope in traverse_scope(tree)
                 for node, source in scope.selected_sources.values() if isinstance(source, Scope)}
    return {(t.catalog, t.db, t.name) for t in tree.find_all(exp.Table) if id(t) not in from_with}

def validate(sql: str) -> list[str]:
    """Returns a list of problems. An empty list means the rule is safe, but Spark may still reject it."""
    try:
        statements = [s for s in sqlglot.parse(sql, read=SparkSQL) if s]
    except sqlglot.errors.SqlglotError as e:
        return [f"Not valid Spark SQL: {str(e)[:150]}"]
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return ["Exactly one SELECT statement is allowed."]
    tree, errors = statements[0], []
    try:
        tables = real_tables(tree)
    except sqlglot.errors.SqlglotError:
        tables = None
    if tables != {("", "", "input")}:      # db catches Spark's csv.`/some/file` trick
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