"""Question quality assessment + difficulty classification (heuristic, explainable)."""
import re
from app.ai.ambiguity import detect


def assess(text: str, options: list[dict], labelled_difficulty: str) -> dict:
    amb = detect(text, options)
    score = 100.0
    notes = []
    wc = len(text.split())
    if wc < 6: score -= 20; notes.append("stem is very short")
    if wc > 80: score -= 10; notes.append("stem is long")
    lens = [len(o["option_text"]) for o in options]
    if lens and max(lens) > 3 * max(1, min(lens)) and max(lens) > 20:
        score -= 10; notes.append("option lengths are unbalanced (length cue)")
    for i in amb["issues"]:
        score -= {"HIGH": 30, "MEDIUM": 10}.get(i["severity"], 5)
        notes.append(i["detail"])
    return {"quality_score": max(0.0, round(score, 2)), "notes": notes, "difficulty_estimate": estimate_difficulty(text, labelled_difficulty),
            "ambiguity": amb}


def estimate_difficulty(text: str, labelled: str) -> dict:
    nums = [abs(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    steps = len(re.findall(r"\b(and|then|after|if|when|while|given)\b", text.lower()))
    complexity = len(text.split()) / 20 + steps * 0.7 + len(nums) * 0.4 + sum(1 for n in nums if n >= 100) * 0.3 + (1.5 if re.search(r"integral|derivative|probability|complexity|normal form", text.lower()) else 0)
    est = "EASY" if complexity < 2.4 else ("MEDIUM" if complexity < 4.2 else "HARD")
    return {"estimate": est, "complexity": round(complexity, 2), "labelled": labelled, "agrees": est == labelled}
