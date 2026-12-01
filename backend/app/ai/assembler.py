"""AI Service 1: constraint-based paper assembly engine (NOT generative).

Subject counts are satisfied by construction (we only swap within a subject). Difficulty counts, topic
minimums, total marks, exposure cap, duplicate avoidance and near-duplicate similarity are minimised as a
penalty by randomised local search. A candidate is returned only if penalty == 0; the database re-validates it.
"""
from collections import Counter
from dataclasses import dataclass
import secrets
import numpy as np

ALGORITHM_VERSION = "cs-localsearch-1.0"


@dataclass
class Rules:
    num_questions: int
    total_marks: float
    subject: dict[int, int]        # subject_id -> exact count
    difficulty: dict[str, int]     # difficulty -> exact count
    topic_min: dict[int, int]      # topic_id -> minimum
    max_exposure: float


class RNG:
    def __init__(self, seed: int | None = None):
        import random
        self._r = random.Random(seed) if seed is not None else random.SystemRandom()

    def __getattr__(self, n):
        return getattr(self._r, n)


def _penalty(sel: list[int], pool, rules: Rules, sim: np.ndarray | None, sim_thr: float) -> float:
    sub, dif, top = Counter(), Counter(), Counter()
    marks = 0.0
    for i in sel:
        q = pool[i]
        sub[q["subject_id"]] += 1; dif[q["difficulty"]] += 1; top[q["topic_id"]] += 1; marks += float(q["marks"])
    p = sum(abs(sub[k] - v) for k, v in rules.subject.items()) * 5
    p += sum(abs(dif[k] - v) for k, v in rules.difficulty.items()) * 3
    p += sum(max(0, v - top[k]) for k, v in rules.topic_min.items()) * 4
    p += abs(marks - rules.total_marks)
    if sim is not None:
        s = np.array(sel)
        p += float((np.triu(sim[np.ix_(s, s)], 1) >= sim_thr).sum()) * 2
    return p


def assemble(pool: list[dict], rules: Rules, rng: RNG, sim: np.ndarray | None = None, sim_thr: float = 0.85,
             max_iter: int = 6000) -> list[int] | None:
    """pool: dicts with version_id, question_id, subject_id, topic_id, difficulty, marks, exposure_score.
    Returns ordered version_ids or None when the constraints cannot be met."""
    cand = [i for i, q in enumerate(pool) if float(q["exposure_score"]) <= rules.max_exposure]
    by_subject: dict[int, list[int]] = {}
    for i in cand:
        by_subject.setdefault(pool[i]["subject_id"], []).append(i)
    sel: list[int] = []
    for s, n in rules.subject.items():
        if len(by_subject.get(s, [])) < n:
            return None
        sel += rng.sample(by_subject[s], n)
    cur = _penalty(sel, pool, rules, sim, sim_thr)
    for _ in range(max_iter):
        if cur == 0:
            break
        pos = rng.randrange(len(sel))
        subj = pool[sel[pos]]["subject_id"]
        options = [i for i in by_subject[subj] if i not in sel]
        if not options:
            continue
        new = rng.choice(options)
        trial = sel.copy(); trial[pos] = new
        p = _penalty(trial, pool, rules, sim, sim_thr)
        if p <= cur:
            sel, cur = trial, p
    if cur != 0:
        return None
    # ordering: grouped by subject (sections), random within section
    rng.shuffle(sel)
    sel.sort(key=lambda i: pool[i]["subject_id"])
    return [pool[i]["version_id"] for i in sel]
