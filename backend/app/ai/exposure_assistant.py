"""AI Service 5: exposure risk assistant (ADVISORY). The authoritative exposure score is computed in SQL
(update_question_exposure); this module only explains / highlights unusual access patterns."""
import numpy as np
from sklearn.ensemble import IsolationForest


def explain(question_code: str, components: dict, access_rows: list[dict]) -> dict:
    notes = []
    raw = components.get("raw", {})
    if raw.get("out_of_scope_accesses", 0):
        notes.append(f"{raw['out_of_scope_accesses']} out-of-scope access attempt(s) recorded")
    if raw.get("authorized_viewers", 0) >= 5:
        notes.append(f"{raw['authorized_viewers']} distinct authorised viewers - exposure grows with each additional viewer")
    by_user: dict[int, int] = {}
    for a in access_rows:
        by_user[a["user_id"]] = by_user.get(a["user_id"], 0) + 1
    top = sorted(by_user.items(), key=lambda t: -t[1])[:3]
    if top and top[0][1] >= 5:
        notes.append(f"user {top[0][0]} viewed this question {top[0][1]} times (repeat access)")
    night = [a for a in access_rows if a["accessed_at"].hour < 6]
    if night:
        notes.append(f"{len(night)} access(es) between 00:00 and 06:00")
    dominant = max(("viewers", "frequency", "unusual", "alerts"), key=lambda k: components.get(k, 0))
    return {"question": question_code, "dominant_factor": dominant, "notes": notes or ["no unusual access pattern detected"],
            "disclaimer": "Advisory only. The authoritative score is the database-computed exposure_score."}


def anomalous_users(features: dict[int, list[float]], contamination: float = 0.15) -> dict[int, float]:
    """Supporting ML (IsolationForest) over per-user access features. Output is a statistical outlier score in
    [0,100], NOT evidence of wrongdoing or collusion."""
    if len(features) < 6:
        return {}
    ids = list(features)
    X = np.array([features[i] for i in ids], dtype=float)
    m = IsolationForest(n_estimators=100, contamination=contamination, random_state=7).fit(X)
    s = -m.score_samples(X)
    lo, hi = s.min(), s.max()
    return {i: round(float((v - lo) / (hi - lo + 1e-9) * 100), 1) for i, v in zip(ids, s)}
