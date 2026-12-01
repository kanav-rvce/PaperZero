"""AI Service 2: independent subject solver.

Deliberately independent of the question author: it re-derives the answer from the question TEXT only
(pattern-based symbolic solvers + a small knowledge base) and compares with the protected key. With a real LLM
provider the same interface can be backed by a model; the local fallback abstains when it cannot solve.
Disagreements are FLAGGED for human review - the official key is never modified.
"""
import math, re
from fractions import Fraction


def fmt(x) -> str:
    if isinstance(x, Fraction):
        return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _i(m, k): return int(m.group(k))


_RULES: list[tuple[re.Pattern, callable]] = []


def rule(pattern: str):
    def deco(fn):
        _RULES.append((re.compile(pattern, re.S), fn)); return fn
    return deco


@rule(r"(?:Solve for x|Find x|Determine x)[:,]? (\d+)x \+ (\d+) = (\d+)")
def _(m): return fmt(Fraction(_i(m, 3) - _i(m, 2), _i(m, 1)))
@rule(r"If x \+ y = (\d+) and x - y = (\d+), what is the value of x\?")
def _(m): return fmt(Fraction(_i(m, 1) + _i(m, 2), 2))
@rule(r"product of the roots of (\d+)x\^2 - (\d+)x \+ (\d+) = 0")
def _(m): return fmt(Fraction(_i(m, 3), _i(m, 1)))
@rule(r"derivative of f\(x\) = (\d+)x\^(\d+) at x = (\d+)")
def _(m): return fmt(_i(m, 1) * _i(m, 2) * _i(m, 3) ** (_i(m, 2) - 1))
@rule(r"definite integral of (\d+)x from 0 to (\d+)")
def _(m): return fmt(Fraction(_i(m, 1) * _i(m, 2) ** 2, 2))
@rule(r"tangent to y = x\^2 \+ (\d+)x at x = (\d+)")
def _(m): return fmt(2 * _i(m, 2) + _i(m, 1))
@rule(r"die is rolled once.*?greater than (\d)")
def _(m): return fmt(Fraction(6 - _i(m, 1), 6))
@rule(r"(\d+) red and (\d+) blue balls.*?red\?")
def _(m): return fmt(Fraction(_i(m, 1), _i(m, 1) + _i(m, 2)))
@rule(r"(\d+) distinct books")
def _(m): return fmt(math.factorial(_i(m, 1)))
@rule(r"accelerates uniformly at (\d+) m/s\^2 for (\d+) s\. What is its final velocity")
def _(m): return fmt(_i(m, 1) * _i(m, 2)) + " m/s"
@rule(r"moving at (\d+) m/s accelerates at (\d+) m/s\^2 for (\d+) s")
def _(m): return fmt(_i(m, 1) * _i(m, 3) + _i(m, 2) * _i(m, 3) ** 2 / 2) + " m"
@rule(r"dropped from rest.*?g = 10 m/s\^2.*?after (\d+) s")
def _(m): return fmt(10 * _i(m, 1)) + " m/s"
@rule(r"resistor of (\d+) ohm is connected across a (\d+) V battery")
def _(m): return fmt(Fraction(_i(m, 2), _i(m, 1))) + " A"
@rule(r"resistors of (\d+) ohm and (\d+) ohm are connected in series")
def _(m): return fmt(_i(m, 1) + _i(m, 2)) + " ohm"
@rule(r"(\d+) W appliance runs for (\d+) hours")
def _(m): return fmt(_i(m, 1) * _i(m, 2)) + " Wh"
@rule(r"refractive index of a medium is (\d+(?:\.\d+)?)")
def _(m): return fmt(3 / float(m.group(1))) + " x 10^8 m/s"
@rule(r"convex lens has a focal length of (\d+) cm")
def _(m): return fmt(100 / _i(m, 1)) + " D"
@rule(r"incident on a plane mirror at (\d+) degrees to the normal")
def _(m): return f"{_i(m, 1)} degrees"
@rule(r"How many moles are present in (\d+) g of (\w+)\? \(Molar mass (\d+) g/mol\)")
def _(m): return fmt(Fraction(_i(m, 1), _i(m, 3))) + " mol"
@rule(r"What is the mass of (\d+) mol of (\w+)\? \(Molar mass (\d+) g/mol\)")
def _(m): return fmt(_i(m, 1) * _i(m, 3)) + " g"
@rule(r"2H2 \+ O2 -> 2H2O.*?from (\d+) mol of H2")
def _(m): return f"{_i(m, 1)} mol"
@rule(r"\[H\+\] = 1 x 10\^-(\d+) mol/L")
def _(m): return fmt(_i(m, 1))
@rule(r"\[OH-\] = 1 x 10\^-(\d+) mol/L at 25 C")
def _(m): return fmt(14 - _i(m, 1))
_ELEM = {"hydrogen": (1, "H"), "helium": (2, "He"), "lithium": (3, "Li"), "carbon": (6, "C"), "nitrogen": (7, "N"), "oxygen": (8, "O"),
         "neon": (10, "Ne"), "sodium": (11, "Na"), "magnesium": (12, "Mg"), "aluminium": (13, "Al"), "silicon": (14, "Si"),
         "chlorine": (17, "Cl"), "argon": (18, "Ar"), "potassium": (19, "K"), "calcium": (20, "Ca")}
@rule(r"atomic number of (\w+)\?")
def _(m): return str(_ELEM[m.group(1).lower()][0]) if m.group(1).lower() in _ELEM else None
@rule(r"element has the symbol (\w+)\?")
def _(m): return next((k.capitalize() for k, v in _ELEM.items() if v[1] == m.group(1)), None)
@rule(r"After pushing (\d+) elements? .*?popping (\d+) elements?.*?how many")
def _(m): return fmt(_i(m, 1) - _i(m, 2))
@rule(r"complete binary tree has (\d+) levels")
def _(m): return fmt(2 ** _i(m, 1) - 1)
@rule(r"Binary search on a sorted array of (\d+) elements")
def _(m): return fmt(math.floor(math.log2(_i(m, 1))) + 1)
@rule(r"linear search .*? on (\d+) elements")
def _(m): return fmt(_i(m, 1))
@rule(r"table has (\d+) rows and another has (\d+) rows.*?CROSS JOIN")
def _(m): return fmt(_i(m, 1) * _i(m, 2))
@rule(r"relation R has (\d+) tuples.*?LIMIT (\d+)")
def _(m): return fmt(min(_i(m, 1), _i(m, 2)))

_KB = {  # hand-keyed knowledge base (independent of the question author's key)
    "which data structure follows the last in first out lifo principle": "Stack",
    "which data structure follows the first in first out fifo principle": "Queue",
    "what is the average case time complexity of lookup in a hash table": "O(1)",
    "what is the worst case time complexity of bubble sort": "O(n^2)",
    "what is the time complexity of inserting at the head of a singly linked list": "O(1)",
    "which traversal of a binary search tree visits keys in sorted order": "Inorder",
    "which algorithm technique solves a problem by combining solutions of overlapping subproblems": "Dynamic programming",
    "which algorithm finds shortest paths from one source in a graph with non negative weights": "Dijkstra's algorithm",
    "what is the average case time complexity of merge sort": "O(n log n)",
    "which sql clause filters groups after group by": "HAVING",
    "which normal form removes transitive dependencies": "Third normal form",
    "what does the i in acid stand for": "Isolation",
    "which key uniquely identifies each row of a table": "Primary key",
    "which sql join returns all rows from both tables with nulls for non matches": "FULL OUTER JOIN",
    "which sql command removes all rows quickly without logging individual row deletions": "TRUNCATE",
    "which phenomenon causes a rainbow": "Dispersion",
    "which type of lens is used to correct short sightedness myopia": "Concave lens",
    "what is the ph of pure water at 25 c": "7",
    "which of these is a strong acid": "Hydrochloric acid",
    "which of the following is a noble gas": "Argon",
    "which group of the periodic table contains the alkali metals": "Group 1",
    "which element is a halogen": "Chlorine",
    "what is the si unit of electric charge": "Coulomb",
    "what does the slope of a velocity time graph represent": "Acceleration",
    "which branch of mathematics studies the probability of events": "Probability theory",
}


def solve(text: str) -> str | None:
    t = " ".join(text.split())
    for pat, fn in _RULES:
        m = pat.search(t)
        if m:
            return fn(m)
    key = re.sub(r"[^a-z0-9 ]+", " ", t.lower()); key = " ".join(key.split())
    return _KB.get(key)


def check(text: str, options: list[dict], official_label: str) -> dict:
    """Compare solver result with the official key. verdict: OK | FLAG (disagree) | ABSTAIN (cannot solve)."""
    ans = solve(text)
    if ans is None:
        return {"verdict": "ABSTAIN", "detail": "solver has no method for this question"}
    match = [o["label"] for o in options if o["option_text"].strip().lower() == ans.strip().lower()]
    if not match:
        return {"verdict": "FLAG", "solver_answer": ans, "detail": "solver's answer does not appear among the options (stem/options may be wrong)"}
    if match[0] != official_label:
        return {"verdict": "FLAG", "solver_answer": ans, "solver_label": match[0], "official_label": official_label,
                "detail": "solver disagrees with the protected answer key; official key left UNCHANGED"}
    return {"verdict": "OK", "solver_answer": ans, "solver_label": match[0]}
