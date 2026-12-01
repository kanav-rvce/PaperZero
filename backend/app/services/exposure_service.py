from app.core.permissions import Ctx
from app.db.session import rows, one, scalar
from app.ai import exposure_assistant


def refresh_all(ctx: Ctx) -> dict:
    return {"questions_scored": scalar(ctx.conn, "SELECT refresh_all_exposure()")}


def question_exposure(ctx: Ctx, qid: int) -> dict:
    q = one(ctx.conn, "SELECT id, question_code, status, exposure_score, exposure_level FROM v_question_current WHERE id=:q", q=qid)
    if not q:
        return {}
    hist = rows(ctx.conn, "SELECT score, level, components, computed_at FROM exposure_history WHERE question_id=:q ORDER BY id", q=qid)
    comps = hist[-1]["components"] if hist else {}
    acc = rows(ctx.conn, "SELECT user_id, accessed_at, in_scope, access_type FROM question_access_logs WHERE question_id=:q ORDER BY accessed_at", q=qid)
    weights = one(ctx.conn, "SELECT value FROM system_settings WHERE key='exposure.weights'")
    return {"question": q, "components": comps, "weights": weights["value"] if weights else None, "history": hist,
            "assistant": exposure_assistant.explain(q["question_code"], comps, acc)}


def analytics(ctx: Ctx) -> dict:
    return {
        "distribution": rows(ctx.conn, "SELECT exposure_level AS level, count(*) AS questions FROM v_question_current WHERE NOT is_canary GROUP BY 1 ORDER BY 1"),
        "by_subject": rows(ctx.conn, "SELECT * FROM mv_question_exposure_analytics ORDER BY subject_code, exposure_level"),
        "top": rows(ctx.conn, "SELECT question_code, question_id, status, subject_code, topic_name, exposure_score, exposure_level, authorized_viewers, out_of_scope_accesses, alerts FROM v_question_exposure ORDER BY exposure_score DESC LIMIT 15"),
        "trend": rows(ctx.conn, "SELECT date_trunc('day', computed_at)::date AS day, round(avg(score),2) AS avg_score, max(score) AS max_score FROM exposure_history GROUP BY 1 ORDER BY 1"),
    }
