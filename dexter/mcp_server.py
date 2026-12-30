import os
from mcp.server.fastmcp import FastMCP
from dexter.rag import search
from dexter.validator import validate
if os.getenv("PREVIEW_ENGINE") == "duckdb":   # the hosted demo: Spark does not fit in 512 MB
    from dexter.duck_run import check_rule, count_rows, run_rule
else:
    from dexter.spark_run import check_rule, count_rows, run_rule

mcp = FastMCP("dexter-tools")

@mcp.tool()
def search_specs(query: str) -> dict:
    """Find file specs and business rules relevant to a request."""
    return {"hits": search(query)}

@mcp.tool()
def validate_rule(sql: str) -> dict:
    """Check a Spark SQL rule. An empty error list means it is safe and can be planned."""
    return {"errors": validate(sql) or check_rule(sql)}   # check_rule runs only if validate found nothing

@mcp.tool()
def preview_rule(sql: str) -> dict:
    """Sample 3 rows and count the rest, read-only. This is all a person sees before approving."""
    errors = validate(sql)
    if errors:
        return {"errors": errors, "rows": [], "total": 0}
    return {"errors": [], "rows": run_rule(sql, limit=3), "total": count_rows(sql)}

@mcp.tool()
def export_rule(sql: str) -> dict:
    """The full result, up to 1000 rows. Call only after a person approved the rule."""
    errors = validate(sql)
    return {"errors": errors, "rows": [] if errors else run_rule(sql, limit=1000)}

if __name__ == "__main__":
    mcp.run()   # talks over stdin/stdout, so never print() in this process