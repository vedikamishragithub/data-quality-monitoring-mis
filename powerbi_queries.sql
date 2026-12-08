-- Connect Power BI to MySQL (database: dq_monitor) and import these 4 objects.

-- 1. Daily quality score per table (view created by the script)
SELECT * FROM dq_daily_score;

-- 2. Failed checks for drill-down
SELECT r.run_date, r.feed_name, x.check_type, x.column_name, x.metric_value, x.threshold
FROM dq_results x JOIN dq_runs r ON r.run_id = x.run_id
WHERE x.passed = 0;

-- 3. Alert log
SELECT a.created_at, a.severity, a.message, r.run_date, r.feed_name
FROM dq_alerts a
JOIN dq_results x ON x.result_id = a.result_id
JOIN dq_runs r ON r.run_id = x.run_id;

-- 4. Row volume trend
SELECT run_date, feed_name, rows_loaded, status FROM dq_runs;
