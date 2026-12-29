from mcp.server.fastmcp import FastMCP
from dexter.rag import search
from dexter.spark_run import check_rule, run_rule
from dexter.validator import validate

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
    """Run a rule on the sample file, read-only. Validates again first."""
    errors = validate(sql)
    return {"errors": errors, "rows": [] if errors else run_rule(sql)}

if __name__ == "__main__":
    mcp.run()   # talks over stdin/stdout, so never print() in this process