"""Loads daily feeds into MySQL staging tables, runs 7 data-quality checks,
and writes results to dq_runs / dq_results / dq_alerts.

Run:  set DB_URL=mysql+pymysql://root:YOURPASSWORD@localhost/dq_monitor
      python load_and_check.py
(Quick test without MySQL:  DB_URL=sqlite:///dq_test.db)
"""
import os
from datetime import date, datetime, timedelta
import pandas as pd
from sqlalchemy import (create_engine, MetaData, Table, Column, Integer, String,
                        Date, DateTime, Numeric, Boolean, text)

DB_URL = os.getenv("DB_URL", "mysql+pymysql://root:password@localhost/dq_monitor")
FEEDS_DIR, START, DAYS = "data/feeds", date(2026, 11, 1), 30

NULL_MAX, VOLUME_TOL, IQR_K = 0.05, 0.30, 10     # thresholds

CONTRACT = {
    "orders":    {"cols": ["order_id", "customer_id", "order_date", "amount", "status"], "pk": "order_id", "amount": "amount"},
    "customers": {"cols": ["customer_id", "name", "email", "city", "signup_date"], "pk": "customer_id", "amount": None},
    "payments":  {"cols": ["payment_id", "order_id", "method", "amount", "paid_at"], "pk": "payment_id", "amount": "amount"},
}
SEVERITY = {"freshness": "CRITICAL", "schema": "CRITICAL", "duplicates": "HIGH",
            "referential": "HIGH", "volume": "MEDIUM", "nulls": "MEDIUM", "outliers": "MEDIUM"}

engine = create_engine(DB_URL)
meta = MetaData()
dq_runs = Table("dq_runs", meta,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("run_date", Date), Column("feed_name", String(50)),
    Column("rows_loaded", Integer), Column("status", String(20)))
dq_results = Table("dq_results", meta,
    Column("result_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer), Column("table_name", String(50)), Column("check_type", String(30)),
    Column("column_name", String(50)), Column("metric_value", Numeric(14, 4)),
    Column("threshold", Numeric(14, 4)), Column("passed", Boolean), Column("checked_at", DateTime))
dq_alerts = Table("dq_alerts", meta,
    Column("alert_id", Integer, primary_key=True, autoincrement=True),
    Column("result_id", Integer), Column("severity", String(10)),
    Column("message", String(255)), Column("created_at", DateTime))

VIEW_SQL = """
CREATE VIEW dq_daily_score AS
SELECT r.run_date, r.feed_name AS table_name,
       COUNT(*) AS total_checks, SUM(x.passed) AS passed_checks,
       ROUND(100.0 * SUM(x.passed) / COUNT(*), 1) AS quality_score
FROM dq_runs r JOIN dq_results x ON x.run_id = r.run_id
GROUP BY r.run_date, r.feed_name
"""


def checks_for(feed, c, df, day, history):
    """Return list of (check_type, column, metric, threshold, passed) and a status."""
    res, status = [], "LOADED"
    # 1. schema drift
    missing, extra = set(c["cols"]) - set(df.columns), set(df.columns) - set(c["cols"])
    schema_bad = len(missing) + len(extra)
    res.append(("schema", "all", schema_bad, 0, schema_bad == 0))
    # 2. volume vs 7-day average
    rows = len(df)
    if len(history) >= 3:
        base = sum(history[-7:]) / len(history[-7:])
        dev = abs(rows - base) / base
        ok = dev <= VOLUME_TOL
        res.append(("volume", "rows", round(dev, 4), VOLUME_TOL, ok))
        if ok:
            history.append(rows)
    else:
        history.append(rows)
    if schema_bad:
        return res, "QUARANTINED"
    # 3. null rate per column
    for col in c["cols"]:
        rate = df[col].isna().mean()
        res.append(("nulls", col, round(rate, 4), NULL_MAX, rate <= NULL_MAX))
    # 4. duplicate primary keys
    dups = int(df[c["pk"]].duplicated().sum())
    res.append(("duplicates", c["pk"], dups, 0, dups == 0))
    # 5. outliers (IQR rule)
    if c["amount"]:
        s = pd.to_numeric(df[c["amount"]], errors="coerce").dropna()
        q1, q3 = s.quantile(.25), s.quantile(.75)
        upper = q3 + IQR_K * (q3 - q1)
        n_out = int((s > upper).sum())
        res.append(("outliers", c["amount"], n_out, 0, n_out == 0))
    return res, status


def main():
    with engine.begin() as conn:
        conn.execute(text("DROP VIEW IF EXISTS dq_daily_score"))
        for t in ("stg_orders", "stg_customers", "stg_payments"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
        meta.drop_all(conn)
        meta.create_all(conn)

        history = {f: [] for f in CONTRACT}
        for d in range(DAYS):
            day = START + timedelta(days=d)
            loaded_orders = None
            for feed, c in CONTRACT.items():
                path = f"{FEEDS_DIR}/{feed}_{day}.csv"
                results, rows, status, df = [], 0, "MISSING", None
                # 6. freshness
                if not os.path.exists(path):
                    results.append(("freshness", "file", 0, 1, False))
                else:
                    results.append(("freshness", "file", 1, 1, True))
                    df = pd.read_csv(path)
                    rows = len(df)
                    more, status = checks_for(feed, c, df, day, history[feed])
                    results += more
                    if feed == "orders" and status == "LOADED":
                        loaded_orders = set(df["order_id"])
                    # 7. referential integrity (payments -> orders, same day)
                    if feed == "payments" and status == "LOADED" and loaded_orders is not None:
                        orphans = int((~df["order_id"].isin(loaded_orders)).sum())
                        results.append(("referential", "order_id", orphans, 0, orphans == 0))
                    if status == "LOADED":
                        out = df.copy()
                        out["load_date"] = day
                        out.to_sql(f"stg_{feed}", conn, if_exists="append", index=False)
                run_id = conn.execute(dq_runs.insert().values(
                    run_date=day, feed_name=feed, rows_loaded=rows if status == "LOADED" else 0,
                    status=status)).inserted_primary_key[0]
                now = datetime.now()
                for ctype, col, metric, thr, ok in results:
                    rid = conn.execute(dq_results.insert().values(
                        run_id=run_id, table_name=feed, check_type=ctype, column_name=col,
                        metric_value=metric, threshold=thr, passed=bool(ok), checked_at=now
                    )).inserted_primary_key[0]
                    if not ok:
                        conn.execute(dq_alerts.insert().values(
                            result_id=rid, severity=SEVERITY[ctype], created_at=now,
                            message=f"{day} {feed}.{col}: {ctype} failed (value={metric}, limit={thr})"))
        conn.execute(text(VIEW_SQL))

    with engine.connect() as conn:
        rep = pd.read_sql(text("""SELECT r.run_date, r.feed_name, x.check_type, x.column_name, x.metric_value
                                  FROM dq_results x JOIN dq_runs r ON r.run_id = x.run_id
                                  WHERE x.passed = 0 ORDER BY r.run_date"""), conn)
    print(rep.to_string(index=False))
    rep.to_csv("data/detected_failures.csv", index=False)


if __name__ == "__main__":
    main()
