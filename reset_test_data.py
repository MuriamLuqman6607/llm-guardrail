import argparse
import duckdb

parser = argparse.ArgumentParser(description="Clean up test data in llm_guardrail_dev.duckdb")
parser.add_argument(
    "--all",
    action="store_true",
    help="Delete all rows from llm_span_events, workflow_traces, and spend_anomalies",
)
args = parser.parse_args()

con = duckdb.connect("llm_guardrail_dev.duckdb")

if args.all:
    con.execute("DELETE FROM llm_span_events;")
    con.execute("DELETE FROM workflow_traces;")
    con.execute("DELETE FROM spend_anomalies;")
    print("Cleared all rows from llm_span_events, workflow_traces, and spend_anomalies.")
else:
    con.execute("DELETE FROM llm_span_events WHERE trace_id LIKE 'tr_live_%';")
    con.execute("DELETE FROM workflow_traces WHERE trace_id LIKE 'tr_live_%';")
    con.execute("DELETE FROM spend_anomalies WHERE summary_message LIKE '[tick_%';")
    print("Cleared live test rows (tr_live_% and tick_* alerts).")

counts = con.execute("""
    SELECT
        (SELECT COUNT(*) FROM llm_span_events) AS spans_cnt,
        (SELECT COUNT(*) FROM workflow_traces) AS traces_cnt,
        (SELECT COUNT(*) FROM spend_anomalies) AS anomalies_cnt
""").fetchone()

print(f"Remaining counts -> llm_span_events: {counts[0]}, workflow_traces: {counts[1]}, spend_anomalies: {counts[2]}")
con.close()