import re, time
from collections import deque
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import text
from app.core.permissions import Ctx
from app.db.session import rows, one, scalar, system, tx

DEMO_FILE = Path(__file__).resolve().parents[3] / "database" / "demo_queries.sql"
_RUNS: deque = deque(maxlen=50)


def dashboard(ctx: Ctx) -> dict:
    c = ctx.conn
    return {
        "kpis": one(c, """SELECT
           count(*) FILTER (WHERE NOT is_canary) AS total_questions,
           count(*) FILTER (WHERE status IN ('APPROVED','AVAILABLE_FOR_EXAMINATION')) AS approved_questions,
           count(*) FILTER (WHERE status IN ('SUBMITTED','IDENTITY_VERIFIED','TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW')) AS pending_questions,
           count(*) FILTER (WHERE status IN ('REJECTED')) AS rejected_questions,
           count(*) FILTER (WHERE status = 'QUARANTINED') AS quarantined_questions,
           count(*) FILTER (WHERE exposure_level IN ('HIGH','CRITICAL') AND NOT is_canary) AS high_exposure_questions
           FROM questions""") | {
            "total_examinations": scalar(c, "SELECT count(*) FROM examinations"),
            "active_review_cycles": scalar(c, "SELECT count(*) FROM review_cycles WHERE status = 'OPEN'"),
            "open_alerts": scalar(c, "SELECT count(*) FROM security_alerts WHERE status IN ('OPEN','ACKNOWLEDGED')")},
        "questions_by_subject": rows(c, """SELECT subject_name AS subject, count(*) FILTER (WHERE status IN ('APPROVED','AVAILABLE_FOR_EXAMINATION')) AS approved,
                                           count(*) FILTER (WHERE status IN ('SUBMITTED','IDENTITY_VERIFIED','TECHNICAL_REVIEW','SUBJECT_REVIEW','DIFFICULTY_REVIEW')) AS pending,
                                           count(*) FILTER (WHERE status IN ('REJECTED','REVISION_REQUIRED','QUARANTINED')) AS blocked,
                                           count(*) FILTER (WHERE status IN ('DRAFT')) AS draft
                                           FROM v_question_current WHERE NOT is_canary GROUP BY subject_name ORDER BY subject_name"""),
        "approval_trend": rows(c, """SELECT d::date AS day, coalesce(a.n, 0) AS approved, coalesce(s.n, 0) AS submitted FROM
                                     generate_series(clock_timestamp()::date - 29, clock_timestamp()::date, interval '1 day') d
                                     LEFT JOIN (SELECT created_at::date AS day, count(*) n FROM question_approvals WHERE stage = 'DIFFICULTY_REVIEW' GROUP BY 1) a ON a.day = d::date
                                     LEFT JOIN (SELECT created_at::date AS day, count(*) n FROM questions WHERE NOT is_canary GROUP BY 1) s ON s.day = d::date ORDER BY 1"""),
        "reviewer_workload": rows(c, "SELECT full_name, open_assignments, completed_reviews, overdue FROM v_reviewer_workload ORDER BY completed_reviews + open_assignments DESC"),
        "exposure_distribution": rows(c, "SELECT exposure_level AS level, count(*) AS questions FROM questions WHERE NOT is_canary GROUP BY 1"),
        "alerts_over_time": rows(c, """SELECT created_at::date AS day, count(*) FILTER (WHERE severity IN ('LOW','MEDIUM')) AS low_medium,
                                      count(*) FILTER (WHERE severity = 'HIGH') AS high, count(*) FILTER (WHERE severity = 'CRITICAL') AS critical
                                      FROM security_alerts GROUP BY 1 ORDER BY 1"""),
        "recent_audit": rows(c, """SELECT a.id, a.created_at, a.event_type, a.severity, a.entity_type, a.entity_id, u.full_name AS user_name FROM audit_logs a
                                   LEFT JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT 12"""),
        "reviewer_activity": rows(c, """SELECT u.full_name, count(rr.id) AS reviews_done,
                                        count(rr.id) FILTER (WHERE rr.decision = 'APPROVE') AS approvals,
                                        count(rr.id) FILTER (WHERE rr.decision = 'REJECT') AS rejections,
                                        count(rr.id) FILTER (WHERE rr.decision = 'REQUEST_CHANGES') AS change_requests,
                                        round(avg(extract(epoch FROM (rr.submitted_at - a.assigned_at)) / 3600.0)::numeric, 2) AS avg_turnaround_hours
                                        FROM users u JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id AND r.code = 'REVIEWER'
                                        JOIN review_assignments a ON a.reviewer_id = u.id JOIN review_records rr ON rr.assignment_id = a.id
                                        GROUP BY u.id, u.full_name ORDER BY reviews_done DESC LIMIT 10"""),
    }


def questions_analytics(ctx: Ctx):
    c = ctx.conn
    return {"by_status": rows(c, "SELECT status, count(*) AS n FROM questions WHERE NOT is_canary GROUP BY 1 ORDER BY 2 DESC"),
            "by_subject_difficulty": rows(c, "SELECT subject_name, difficulty, count(*) AS n FROM v_question_current WHERE NOT is_canary GROUP BY 1,2 ORDER BY 1,2"),
            "pending": rows(c, "SELECT * FROM v_pending_approvals ORDER BY days_in_stage DESC LIMIT 30"),
            "vault": rows(c, "SELECT subject_code, count(*) AS n, round(avg(exposure_score),1) AS avg_exposure FROM v_approved_question_vault GROUP BY 1 ORDER BY 1")}


def reviewers_analytics(ctx: Ctx):
    return {"workload": rows(ctx.conn, "SELECT * FROM v_reviewer_workload ORDER BY reviewer_id"),
            "performance": rows(ctx.conn, "SELECT * FROM mv_reviewer_performance ORDER BY reviews_done DESC")}


def database_stats() -> dict:
    with system() as c:   # DBA-style catalogue statistics need pg_catalog access across all tables
        counts = rows(c, """SELECT table_name AS name, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint AS rows
                            FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 2 DESC""")
        tstats = rows(c, """SELECT relname AS name, seq_scan, coalesce(idx_scan,0) AS idx_scan, n_tup_ins AS inserts, n_tup_upd AS updates, n_tup_del AS deletes,
                            pg_total_relation_size(relid) AS bytes FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC""")
        idx = rows(c, """SELECT s.relname AS table, s.indexrelname AS name, s.idx_scan, pg_relation_size(s.indexrelid) AS bytes, i.indexdef AS definition
                         FROM pg_stat_user_indexes s JOIN pg_indexes i ON i.indexname = s.indexrelname AND i.schemaname = s.schemaname ORDER BY s.relname, s.indexrelname""")
        health = one(c, """SELECT current_database() AS database, version() AS version, pg_size_pretty(pg_database_size(current_database())) AS size,
                           d.xact_commit, d.xact_rollback, d.blks_hit, d.blks_read,
                           round(100.0 * d.blks_hit / nullif(d.blks_hit + d.blks_read, 0), 2) AS cache_hit_ratio, d.deadlocks, d.conflicts, d.temp_files,
                           d.numbackends AS connections, pg_postmaster_start_time() AS started_at FROM pg_stat_database d WHERE d.datname = current_database()""")
        growth = rows(c, """SELECT day, events, sum(events) OVER (ORDER BY day) AS cumulative FROM
                            (SELECT created_at::date AS day, count(*) AS events FROM audit_logs GROUP BY 1) x ORDER BY day""")
        mv = rows(c, """SELECT DISTINCT ON (view_name) view_name, refreshed_at, duration_ms FROM matview_refresh_log ORDER BY view_name, id DESC""")
        mvs = rows(c, "SELECT matviewname AS name, ispopulated FROM pg_matviews WHERE schemaname='public'")
        roles = rows(c, """SELECT rolname AS role, rolcanlogin AS can_login FROM pg_roles WHERE rolname LIKE 'paperzero_%' ORDER BY 1""")
        objs = one(c, """SELECT (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal) AS triggers,
                         (SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace) AS functions,
                         (SELECT count(*) FROM pg_views WHERE schemaname='public') AS views,
                         (SELECT count(*) FROM pg_indexes WHERE schemaname='public') AS indexes,
                         (SELECT count(*) FROM pg_policies WHERE schemaname='public') AS rls_policies""")
    return {"total_records": sum(r["rows"] for r in counts), "table_counts": counts, "table_stats": tstats, "indexes": idx, "health": health,
            "audit_growth": growth, "matview_refresh": mv, "matviews": mvs, "roles": roles, "objects": objs, "recent_sql_runs": list(_RUNS)}


def load_demos() -> list[dict]:
    demos, cur = [], None
    for line in DEMO_FILE.read_text().splitlines():
        m = re.match(r"--\s*@demo\s+id=(\S+)\s+title=\"([^\"]+)\"\s+concept=\"([^\"]+)\"", line)
        if m:
            cur = {"id": m.group(1), "title": m.group(2), "concept": m.group(3), "sql": []}
        elif line.strip() == "-- @end" and cur:
            cur["sql"] = "\n".join(cur["sql"]).strip(); demos.append(cur); cur = None
        elif cur is not None:
            cur["sql"].append(line)
    return demos


def run_demo(demo_id: str, user_id: int) -> dict:
    d = next((x for x in load_demos() if x["id"] == demo_id), None)
    if not d:
        raise HTTPException(404, "Unknown demonstration query")
    sql = d["sql"]
    if not re.match(r"^\s*(select|with|explain)\b", sql, re.I):
        raise HTTPException(400, "Only read-only demonstration queries can be executed")
    t0 = time.perf_counter()
    with tx(user_id, "paperzero_readonly", read_only=True) as c:   # READ ONLY + least-privilege role + timeout
        c.execute(text("SET LOCAL statement_timeout = '5s'"))
        res = c.execute(text(sql.rstrip(";")))
        cols = list(res.keys())
        data = [[(v.isoformat() if hasattr(v, "isoformat") else (str(v) if not isinstance(v, (int, float, str, bool, type(None), list, dict)) else v)) for v in r] for r in res.fetchmany(200)]
    ms = round((time.perf_counter() - t0) * 1000, 2)
    with system(user_id) as sc:
        sc.execute(text("SELECT app_log_event(:u,'SQL_DEMO_EXECUTED','sql_demo',:d,'INFO','{}')"), {"u": user_id, "d": demo_id})
    _RUNS.appendleft({"id": demo_id, "title": d["title"], "ms": ms, "rows": len(data)})
    return {"id": demo_id, "title": d["title"], "concept": d["concept"], "sql": sql, "columns": cols, "rows": data, "elapsed_ms": ms}


def matview_vs_live(runs: int = 15) -> dict:
    live = """SELECT subject_code, status, difficulty, count(*) FROM (SELECT s.code AS subject_code, q.status, v.difficulty FROM questions q
              JOIN subjects s ON s.id = q.subject_id JOIN question_versions v ON v.question_id = q.id AND v.version_no = q.current_version_no
              WHERE NOT q.is_canary) x GROUP BY 1,2,3"""
    mv = "SELECT subject_code, status, difficulty, questions FROM mv_subject_question_distribution"
    out = {}
    with system() as c:
        for name, q in (("live_query", live), ("materialized_view", mv)):
            t = []
            for _ in range(runs):
                t0 = time.perf_counter(); c.execute(text(q)).fetchall(); t.append((time.perf_counter() - t0) * 1000)
            out[name] = {"avg_ms": round(sum(t) / len(t), 3), "min_ms": round(min(t), 3)}
        out["speedup"] = round(out["live_query"]["avg_ms"] / max(out["materialized_view"]["avg_ms"], 1e-6), 1)
        out["explain_live"] = [r[0] for r in c.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + live)).fetchall()]
        out["explain_mv"] = [r[0] for r in c.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + mv)).fetchall()]
    return out
