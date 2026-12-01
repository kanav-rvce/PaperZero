"""AI Service 3: ambiguity detector (rule-based, explainable). Flags go to HUMAN review."""
import re

HEDGES = {"approximately", "about", "usually", "generally", "sometimes", "may", "might", "roughly", "typically"}
NUM = re.compile(r"^-?\d+(\.\d+)?$")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9./^-]+", " ", s.lower()).strip()


def _num(s: str):
    s = s.strip().replace(",", "")
    m = re.fullmatch(r"(-?\d+)\s*/\s*(\d+)", s)
    if m:
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(s)
    except ValueError:
        return None


def detect(text: str, options: list[dict]) -> dict:
    issues = []
    texts = [o["option_text"] for o in options]
    norm = [_norm(t) for t in texts]
    if len(set(norm)) < len(norm):
        issues.append({"code": "DUPLICATE_OPTIONS", "severity": "HIGH", "detail": "two options are textually identical"})
    nums = [_num(t) for t in texts]
    if all(n is not None for n in nums) and len({round(n, 9) for n in nums}) < len(nums):
        issues.append({"code": "EQUIVALENT_NUMERIC_OPTIONS", "severity": "HIGH", "detail": "options have the same numeric value (multiple correct answers)"})
    for i, a in enumerate(norm):
        for j, b in enumerate(norm):
            if i != j and a and b and len(a) > 3 and a in b and not NUM.match(a):
                issues.append({"code": "NESTED_OPTIONS", "severity": "MEDIUM", "detail": f"option {options[i]['label']} is contained in option {options[j]['label']}"}); break
    low = text.lower()
    if any(re.search(r"\b(all|none|both) of the above\b", t.lower()) for t in texts):
        issues.append({"code": "ABOVE_OPTION", "severity": "MEDIUM", "detail": "'all/none/both of the above' options hide partial-knowledge cues"})
    words = set(re.findall(r"[a-z]+", low))
    if words & HEDGES:
        issues.append({"code": "HEDGING_LANGUAGE", "severity": "MEDIUM", "detail": f"imprecise wording: {sorted(words & HEDGES)}"})
    if "?" not in text and not re.search(r"\b(find|calculate|determine|evaluate|solve|compute|which|what|how)\b", low):
        issues.append({"code": "NO_CLEAR_QUESTION", "severity": "MEDIUM", "detail": "stem does not pose an explicit question"})
    if len(text.split()) < 5:
        issues.append({"code": "MISSING_CONTEXT", "severity": "MEDIUM", "detail": "very short stem; assumptions may be missing"})
    if re.search(r"\b(assume|assuming)\b", low) is None and re.search(r"\b(g|gravity|acceleration due to gravity)\b", low) and "m/s" in low and "10" not in low and "9.8" not in low:
        issues.append({"code": "MISSING_ASSUMPTION", "severity": "MEDIUM", "detail": "uses gravity without stating g"})
    if len(set(len(t) for t in texts)) == 1 and not all(n is not None for n in nums) and len(texts) > 2:
        pass
    verdict = "FLAG" if any(i["severity"] == "HIGH" for i in issues) else ("FLAG" if len(issues) >= 2 else "OK")
    return {"verdict": verdict, "issues": issues, "translation_check": "not applicable (single-language item)"}
