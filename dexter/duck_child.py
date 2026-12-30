"""Runs one query in DuckDB, then exits. Started with an empty environment, so it holds no secrets.

It reads a job as JSON on stdin and writes the rows as JSON on stdout. It imports nothing from dexter."""
import json, resource, sys

MEMORY = 300 * 1024 * 1024          # hard limit for the whole process (Linux only)
MAX_CELL, MAX_TOTAL = 2000, 500_000  # characters
COLUMNS = {"txn_id": "VARCHAR", "account_id": "VARCHAR", "amount": "DOUBLE", "currency": "VARCHAR",
           "txn_date": "DATE", "status": "VARCHAR", "country": "VARCHAR",
           "client_name": "VARCHAR", "merchant": "VARCHAR", "category": "VARCHAR"}


class TooLarge(Exception):
    pass


def run(job):
    import duckdb
    db = duckdb.connect(":memory:", config={"memory_limit": "128MB", "threads": 1,
                                             "max_temp_directory_size": "0KB",
                                             "autoinstall_known_extensions": False,
                                             "autoload_known_extensions": False,
                                             "allow_community_extensions": False})
    db.execute("CREATE TABLE input AS SELECT * FROM read_csv(?, header=true, columns=?)", [job["csv"], COLUMNS])
    db.execute("CREATE MACRO spark_initcap(s) AS array_to_string(list_transform("   # words split on spaces only
               "string_split(s, ' '), lambda w: upper(w[1]) || lower(w[2:])), ' ')")
    db.execute("SET enable_external_access=false")   # no files and no network from here on
    db.execute("SET lock_configuration=true")        # and no way to switch it back on
    cursor = db.execute(job["sql"])
    names = [d[0] for d in cursor.description or []]
    rows, total = [], 0
    for _ in range(job["limit"]):
        values = cursor.fetchone()
        if values is None:
            break
        cells = [str(v) for v in values]
        total += sum(len(c) for c in cells)
        if total > MAX_TOTAL or any(len(c) > MAX_CELL for c in cells):
            raise TooLarge("The result is too large.")
        rows.append(dict(zip(names, cells)))
    return rows


def main():
    job = json.load(sys.stdin)
    resource.setrlimit(resource.RLIMIT_CPU, (job["timeout"], job["timeout"]))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_DATA, (MEMORY, MEMORY))
    try:
        out = {"rows": run(job)}
    except Exception as e:
        out = {"error": (str(e).splitlines() or [type(e).__name__])[0][:200]}
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
