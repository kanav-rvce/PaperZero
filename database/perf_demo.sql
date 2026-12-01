-- =====================================================================
-- PaperZero :: perf_demo.sql -- index before/after with EXPLAIN ANALYZE on a 500k-row scratch copy of the
-- question_access_logs access pattern (TEMP tables: the real data is never touched).
--   psql -d paperzero -U paperzero_owner -f database/perf_demo.sql
-- =====================================================================
\timing off
CREATE TEMP TABLE perf_logs AS
SELECT g AS id, (g % 5000) + 1 AS question_id, (g % 40) + 1 AS user_id,
       now() - (random() * interval '90 days') AS accessed_at, (random() < 0.02) AS out_of_scope
FROM generate_series(1, 500000) g;
ANALYZE perf_logs;

\echo '--- BEFORE: no index (sequential scan) -----------------------------------------'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, SUMMARY ON)
SELECT count(*) FROM perf_logs WHERE user_id = 17 AND accessed_at BETWEEN now() - interval '10 minutes' AND now();

CREATE INDEX perf_user_time ON perf_logs (user_id, accessed_at);   -- same shape as idx_qal_user_time
ANALYZE perf_logs;
\echo '--- AFTER: composite index (user_id, accessed_at) ------------------------------'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, SUMMARY ON)
SELECT count(*) FROM perf_logs WHERE user_id = 17 AND accessed_at BETWEEN now() - interval '10 minutes' AND now();

\echo '--- partial index for out-of-scope scans (idx_qal_out_of_scope) ----------------'
EXPLAIN (ANALYZE, COSTS OFF, SUMMARY ON) SELECT user_id, count(*) FROM perf_logs WHERE out_of_scope GROUP BY user_id;
CREATE INDEX perf_oos ON perf_logs (user_id, question_id) WHERE out_of_scope;
ANALYZE perf_logs;
EXPLAIN (ANALYZE, COSTS OFF, SUMMARY ON) SELECT user_id, count(*) FROM perf_logs WHERE out_of_scope GROUP BY user_id;
