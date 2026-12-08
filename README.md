# Data Quality and Pipeline Monitoring MIS

Monitors the health of daily data feeds: loads CSVs into MySQL, runs 7 automated
checks, scores each table per day, logs alerts, and feeds a Power BI dashboard.

## Setup (about 10 minutes)
1. MySQL: `CREATE DATABASE dq_monitor;`
2. `pip install -r requirements.txt`
3. Set the connection (Windows): `set DB_URL=mysql+pymysql://root:YOURPASSWORD@localhost/dq_monitor`
4. `python generate_data.py` (data is already included in `data/feeds`, so this is optional)
5. `python load_and_check.py`  -> fills `stg_*`, `dq_runs`, `dq_results`, `dq_alerts`, view `dq_daily_score`
6. Open Power BI -> Get Data -> MySQL -> run the queries in `powerbi_queries.sql`

## Data
30 days (2026-11-01 to 2026-11-30), 3 feeds: orders (~500/day), customers (100/day), payments (~480/day).
88 files, because day 7 has no orders or payments file.

## Checks
| Check | Rule |
|---|---|
| Freshness | file for the day exists |
| Schema drift | columns match the expected contract |
| Volume | row count within +/-30% of the previous 7-day average |
| Null rate | each column at most 5% nulls |
| Duplicates | primary key repeats = 0 |
| Outliers | amount above Q3 + 10 x IQR = 0 |
| Referential integrity | every payment's order_id exists in that day's orders |

Quality score = passed checks / total checks x 100 (per table, per day).
Feeds that fail the schema check are quarantined (not loaded).

## Injected faults vs detected (answer key)
| Day | Feed | Injected | Detected by |
|---|---|---|---|
| 7 | orders, payments | missing file | freshness |
| 12 | customers | 15% null emails | nulls |
| 15 | orders | 30 duplicate order_ids | duplicates |
| 18 | orders, payments | volume drop | volume |
| 20 | orders | `amount` renamed `amt` | schema |
| 23 | orders | 5 amounts = 9,999,999 | outliers |
| 26 | payments | 20 orphan order_ids | referential |

All 9 are caught with zero false alarms (`data/detected_failures.csv` is written after each run;
compare it with `data/answer_key.csv`).

## Power BI pages
1. **Overview:** card per table showing the latest score (green 95+, amber 80-95, red below 80)
2. **Trend:** line chart of `quality_score` by `run_date`, one line per table; the fault days should dip
3. **Failed checks:** matrix of feed x check_type with a drill-through to column and value
4. **Alert log:** table sorted by `created_at` with severity colouring

Useful DAX:
```
Avg Score = AVERAGE(dq_daily_score[quality_score])
Failed Checks = COUNTROWS(failed_checks)
Critical Alerts = CALCULATE(COUNTROWS(alerts), alerts[severity] = "CRITICAL")
```

## Resume line
Built an automated data quality monitoring system in Python and MySQL running 7 check types
across 3 daily feeds (30 days, 9 injected faults, 100% detected), with a Power BI dashboard
scoring table health and logging severity-ranked alerts.

## Ideas to extend
Email or Slack alert on CRITICAL, Airflow or Task Scheduler for daily runs, a `dq_thresholds` table so limits are configurable.
