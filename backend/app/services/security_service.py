import json, statistics
from fastapi import HTTPException
from sqlalchemy import text
from app.core.permissions import Ctx
from app.db.session import rows, one, scalar, system
from app.ai.exposure_assistant import anomalous_users

WEIGHTS = {"burst": 0.25, "out_of_scope": 0.25, "failed_logins": 0.10, "device_change": 0.10, "repeat_access": 0.10, "collaboration": 0.20}


def alerts(ctx: Ctx, status=None, severity=None, alert_type=None, limit=50, offset=0):
    w, p = ["true"], {}
    for k, v, c in [("s", status, "a.status = :s"), ("sev", severity, "a.severity = :sev"), ("t", alert_type, "a.alert_type = :t")]:
        if v:
            w.append(c); p[k] = v
    W = " AND ".join(w)
    return {"total": scalar(ctx.conn, f"SELECT count(*) FROM security_alerts a WHERE {W}", **p),
            "items": rows(ctx.conn, f"""SELECT a.*, u.full_name AS user_name, 'Q-' || lpad(a.question_id::text, 5, '0') AS question_code
                                       FROM security_alerts a LEFT JOIN users u ON u.id = a.user_id WHERE {W} ORDER BY a.id DESC LIMIT :l OFFSET :o""", l=limit, o=offset, **p)}


def access_logs(ctx: Ctx, user_id=None, in_scope=None, question_id=None, limit=50, offset=0):
    w, p = ["true"], {}
    if user_id: w.append("l.user_id = :u"); p["u"] = user_id
    if question_id: w.append("l.question_id = :q"); p["q"] = question_id
    if in_scope is not None: w.append("l.in_scope = :i"); p["i"] = in_scope
    W = " AND ".join(w)
    return {"total": scalar(ctx.conn, f"SELECT count(*) FROM question_access_logs l WHERE {W}", **p),
            "items": rows(ctx.conn, f"""SELECT l.id, l.question_id, 'Q-' || lpad(l.question_id::text, 5, '0') AS question_code, l.user_id, u.full_name AS user_name,
                                       l.access_type, l.in_scope, l.ip_address, l.accessed_at FROM question_access_logs l JOIN users u ON u.id = l.user_id
                                       WHERE {W} ORDER BY l.id DESC LIMIT :lim OFFSET :off""", lim=limit, off=offset, **p)}


def set_alert_status(ctx: Ctx, alert_id: int, status: str):
    ctx.conn.execute(text("SELECT update_alert_status(:a,:s,:u)"), {"a": alert_id, "s": status, "u": ctx.uid})


def report_leak(ctx: Ctx, token: str, context: dict):
    with system(ctx.uid) as c:
        aid = scalar(c, "SELECT report_canary_leak(:t, CAST(:c AS jsonb), :u)", t=token, c=json.dumps(context), u=ctx.uid)
        c.execute(text("SELECT app_log_event(:u,'CANARY_REPORTED','canary_token',:t,'CRITICAL','{}')"), {"u": ctx.uid, "t": token[:6] + "..."})
    return {"alert_id": aid}


def _norm(v, cap):
    return round(min(100.0, max(0.0, v / cap * 100.0)), 1)


def graph(conn) -> dict:
    """Reviewer relationship graph + explainable rules (no claim of proven collusion)."""
    pairs = rows(conn, """
      SELECT a1.reviewer_id AS a, a2.reviewer_id AS b, count(DISTINCT a1.cycle_id) AS shared_questions,
             count(DISTINCT a1.cycle_id) FILTER (WHERE a1.randomization_id IS NULL OR a2.randomization_id IS NULL) AS non_random
      FROM review_assignments a1 JOIN review_assignments a2 ON a1.cycle_id = a2.cycle_id AND a1.reviewer_id < a2.reviewer_id
      WHERE a1.status IN ('ASSIGNED','COMPLETED') AND a2.status IN ('ASSIGNED','COMPLETED')
      GROUP BY a1.reviewer_id, a2.reviewer_id""")
    counts = [x["shared_questions"] for x in pairs]
    mean = statistics.mean(counts) if counts else 0
    sd = statistics.pstdev(counts) if len(counts) > 1 else 0
    unusual = [x | {"expected": round(mean, 1), "z": round((x["shared_questions"] - mean) / sd, 2) if sd else 0}
               for x in pairs if sd and (x["shared_questions"] - mean) / sd >= 2 and x["shared_questions"] >= 5]
    directed = rows(conn, """SELECT a.reviewer_id AS reviewer, q.creator_id AS creator, count(*) AS n FROM review_assignments a
                             JOIN review_cycles c ON c.id = a.cycle_id JOIN questions q ON q.id = c.question_id
                             WHERE a.status IN ('ASSIGNED','COMPLETED') GROUP BY 1, 2""")
    dm = {(d["reviewer"], d["creator"]): d["n"] for d in directed}
    reciprocal = [{"a": a, "b": b, "a_reviews_b": n, "b_reviews_a": dm[(b, a)]} for (a, b), n in dm.items() if a < b and (b, a) in dm]
    conflicts = rows(conn, """SELECT user_a AS a, user_b AS b, relationship_type FROM reviewer_relationships""")
    users = {u["id"]: u for u in rows(conn, """SELECT u.id, u.full_name, i.code AS institution, array_agg(r.code ORDER BY r.code) AS roles FROM users u
                                               JOIN institutions i ON i.id = u.institution_id JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id
                                               GROUP BY u.id, u.full_name, i.code""")}
    nodes_ids = {x["a"] for x in pairs} | {x["b"] for x in pairs} | {d["reviewer"] for d in directed}
    nodes = [users[i] for i in nodes_ids if i in users]
    edges = [{"a": x["a"], "b": x["b"], "type": "CO_REVIEW", "weight": x["shared_questions"], "non_random": x["non_random"]} for x in pairs]
    edges += [{"a": r["a"], "b": r["b"], "type": "RECIPROCAL", "weight": min(r["a_reviews_b"], r["b_reviews_a"])} for r in reciprocal]
    # clusters: connected components over "unusual" pairs
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for u in unusual:
        parent[find(u["a"])] = find(u["b"])
    groups: dict[int, list[int]] = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    clusters = [sorted(g) for g in groups.values() if len(g) >= 2]
    return {"nodes": nodes, "edges": edges, "unusual_overlaps": unusual, "reciprocal": reciprocal, "clusters": clusters, "declared_conflicts": conflicts,
            "stats": {"pairs": len(pairs), "mean_shared": round(mean, 2), "stdev_shared": round(sd, 2)},
            "disclaimer": "Statistical overlap is a prompt for human review; it does not prove collusion."}


def insider_risk(ctx: Ctx, persist: bool = False) -> dict:
    conn = ctx.conn
    base = rows(conn, """
      WITH acc AS (SELECT user_id, question_id, accessed_at, in_scope FROM question_access_logs WHERE accessed_at > clock_timestamp() - interval '90 days'),
      win AS (SELECT user_id, count(*) OVER (PARTITION BY user_id ORDER BY accessed_at RANGE BETWEEN INTERVAL '10 minutes' PRECEDING AND CURRENT ROW) AS c FROM acc),
      burst AS (SELECT user_id, max(c) AS max_burst FROM win GROUP BY user_id),
      agg AS (SELECT user_id, count(*) AS total, count(*) FILTER (WHERE NOT in_scope) AS oos,
                     count(*) FILTER (WHERE extract(hour FROM accessed_at) < 6) AS night FROM acc GROUP BY user_id),
      rep AS (SELECT user_id, max(n) AS repeat_max FROM (SELECT user_id, question_id, count(*) n FROM acc GROUP BY 1, 2) x GROUP BY user_id),
      fl AS (SELECT user_id, count(*) AS failed FROM audit_logs WHERE event_type = 'LOGIN_FAILED' AND user_id IS NOT NULL GROUP BY user_id),
      dev AS (SELECT user_id, count(DISTINCT device_fingerprint) AS devices, count(DISTINCT ip_address) AS ips FROM authentication_sessions GROUP BY user_id)
      SELECT u.id AS user_id, u.full_name, i.code AS institution, array_agg(DISTINCT r.code) AS roles,
             coalesce(agg.total,0) AS total, coalesce(agg.oos,0) AS oos, coalesce(burst.max_burst,0) AS max_burst, coalesce(rep.repeat_max,0) AS repeat_max,
             coalesce(fl.failed,0) AS failed, coalesce(dev.devices,0) AS devices, coalesce(dev.ips,0) AS ips, coalesce(agg.night,0) AS night
      FROM users u JOIN institutions i ON i.id = u.institution_id JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id
      LEFT JOIN agg ON agg.user_id = u.id LEFT JOIN burst ON burst.user_id = u.id LEFT JOIN rep ON rep.user_id = u.id
      LEFT JOIN fl ON fl.user_id = u.id LEFT JOIN dev ON dev.user_id = u.id
      GROUP BY u.id, u.full_name, i.code, agg.total, agg.oos, burst.max_burst, rep.repeat_max, fl.failed, dev.devices, dev.ips, agg.night""")
    g = graph(conn)
    collab: dict[int, float] = {}
    for u in g["unusual_overlaps"]:
        for k in (u["a"], u["b"]):
            collab[k] = max(collab.get(k, 0), min(100.0, 40 + 20 * u["z"]))
    for r in g["reciprocal"]:
        for k in (r["a"], r["b"]):
            collab[k] = max(collab.get(k, 0), 70.0)
    for e in g["edges"]:
        if e["type"] == "CO_REVIEW" and e.get("non_random"):
            for k in (e["a"], e["b"]):
                collab[k] = max(collab.get(k, 0), min(100.0, 30 + 10 * e["non_random"]))
    thr = int(scalar(conn, "SELECT (value)::text::int FROM system_settings WHERE key='monitoring.burst_threshold'") or 50)
    ml = anomalous_users({b["user_id"]: [b["total"], b["oos"], b["max_burst"], b["failed"], b["devices"], b["repeat_max"]] for b in base if b["total"] or b["failed"]})
    out = []
    for b in base:
        f = {"burst": _norm(b["max_burst"], thr), "out_of_scope": _norm(b["oos"], 5), "failed_logins": _norm(b["failed"], 5),
             "device_change": _norm(max(0, b["devices"] - 1), 3), "repeat_access": _norm(max(0, b["repeat_max"] - 3), 7),
             "collaboration": round(collab.get(b["user_id"], 0), 1)}
        score = round(sum(f[k] * WEIGHTS[k] for k in WEIGHTS), 2)
        level = scalar(conn, "SELECT exposure_level_for(CAST(:s AS numeric))", s=score)
        out.append({**b, "factors": f, "score": score, "level": level, "ml_outlier_score": ml.get(b["user_id"]),
                    "explanation": [f"{k.replace('_', ' ')}: {v}/100 (weight {WEIGHTS[k]})" for k, v in sorted(f.items(), key=lambda kv: -kv[1]) if v > 0][:4]})
    out.sort(key=lambda x: -x["score"])
    if persist:
        with system(ctx.uid) as sc:
            for o in out:
                if o["score"] > 0:
                    sc.execute(text("SELECT store_risk_score(:u,CAST(:s AS numeric),:l,CAST(:f AS jsonb))"), {"u": o["user_id"], "s": o["score"], "l": o["level"], "f": json.dumps(o["factors"])})
                if o["level"] in ("HIGH", "CRITICAL"):
                    sc.execute(text("SELECT raise_alert('INSIDER_RISK',:sev,:u,NULL,CAST(:s AS numeric),:d,CAST(:e AS jsonb),1440)"),
                               {"sev": o["level"], "u": o["user_id"], "s": o["score"], "d": f"Composite insider-risk score {o['score']} ({o['level']})", "e": json.dumps(o["factors"])})
            sc.execute(text("SELECT app_log_event(:u,'RISK_SCAN','users',NULL,'NOTICE','{}')"), {"u": ctx.uid})
    return {"scores": out, "graph": g, "weights": WEIGHTS, "model": "explainable weighted rules; IsolationForest outlier score shown separately as advisory"}
