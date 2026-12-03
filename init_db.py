import duckdb

con = duckdb.connect("llm_guardrail_dev.duckdb")

with open("schema.sql", "r", encoding="utf-8") as f:
    sql_script = f.read()

con.execute(sql_script)
print("Tables:", con.execute("SHOW TABLES;").fetchall())
con.close()