import sys
import main

source_id = sys.argv[1]
with main.conn() as connection:
    result = connection.execute(
        "UPDATE source_state SET next_run_at=now(),failures=0 WHERE source_id=%s RETURNING source_id,cursor_value",
        (source_id,),
    ).fetchone()
print(result, flush=True)
