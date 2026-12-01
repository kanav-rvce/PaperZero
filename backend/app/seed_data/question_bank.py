"""Synthetic question generator (entirely fictional, parameterised templates + short concept bank)."""
import math, random
from fractions import Fraction
from app.ai.solver import fmt

MARKS = {"EASY": 1, "MEDIUM": 2, "HARD": 3}


def _num_options(c, unit, rng):
    pool = [c * 2, c / 2, c + 1, c - 1, c + 3, c * 3, c - 2, c + 5, c + 10, c * 4]
    out = []
    for v in pool:
        if v > 0 and abs(v - c) > 1e-9 and fmt(v) not in [fmt(x) for x in out] and (abs(c - round(c)) > 1e-9 or abs(v - round(v)) < 1e-9):
            out.append(v)
    rng.shuffle(out)
    return [fmt(c) + unit] + [fmt(v) + unit for v in out[:3]]


def _frac_options(c: Fraction, rng):
    cand = {Fraction(n, d) for d in (2, 3, 4, 5, 6, 8, 10, 12) for n in range(1, d)} - {c}
    cand = sorted(cand); rng.shuffle(cand)
    return [fmt(c)] + [fmt(x) for x in cand[:3]]


def _mk(subj, topic, diff, text, correct, others, rng):
    opts = [correct] + list(others)
    rng.shuffle(opts)
    labels = "ABCD"
    return {"subject": subj, "topic": topic, "difficulty": diff, "text": text,
            "options": [{"label": labels[i], "text": o} for i, o in enumerate(opts)],
            "correct": labels[opts.index(correct)], "marks": MARKS[diff]}


def _numeric(subj, topic, diff, text, value, unit, rng):
    o = _num_options(value, unit, rng)
    return _mk(subj, topic, diff, text, o[0], o[1:], rng)


def _frac(subj, topic, diff, text, value, rng):
    o = _frac_options(value, rng)
    return _mk(subj, topic, diff, text, o[0], o[1:], rng)


# ----------------------------------------------------------------- templates: (topic, builder)
def t_math(rng):
    L = []
    def algebra1():
        a, x, b = rng.randint(2, 9), rng.randint(2, 15), rng.randint(1, 20)
        stem = rng.choice(["Solve for x", "Find x", "Determine x"])
        return _numeric("MATH", "Algebra", "EASY", f"{stem}: {a}x + {b} = {a * x + b}", x, "", rng)
    def algebra2():
        x, y = rng.randint(5, 20), rng.randint(1, 4)
        return _numeric("MATH", "Algebra", "MEDIUM", f"If x + y = {x + y} and x - y = {x - y}, what is the value of x?", x, "", rng)
    def algebra3():
        a = rng.choice([2, 3, 4, 5]); c = a * rng.randint(1, 6); b = rng.randint(3, 12)
        return _frac("MATH", "Algebra", "HARD", f"What is the product of the roots of {a}x^2 - {b}x + {c} = 0?", Fraction(c, a), rng) if c % a else \
               _numeric("MATH", "Algebra", "HARD", f"What is the product of the roots of {a}x^2 - {b}x + {c} = 0?", c // a, "", rng)
    def calc1():
        a, n, k = rng.randint(2, 6), rng.randint(2, 4), rng.randint(1, 4)
        return _numeric("MATH", "Calculus", "MEDIUM", f"Find the derivative of f(x) = {a}x^{n} at x = {k}.", a * n * k ** (n - 1), "", rng)
    def calc2():
        a, b = rng.randint(1, 6) * 2, rng.randint(2, 6)
        return _numeric("MATH", "Calculus", "HARD", f"Evaluate the definite integral of {a}x from 0 to {b}.", a * b * b // 2, "", rng)
    def calc3():
        a, k = rng.randint(1, 9), rng.randint(1, 8)
        return _numeric("MATH", "Calculus", "EASY", f"What is the slope of the tangent to y = x^2 + {a}x at x = {k}?", 2 * k + a, "", rng)
    def prob1():
        k = rng.randint(1, 4)
        return _frac("MATH", "Probability", "EASY", f"A fair die is rolled once. What is the probability of getting a number greater than {k}?", Fraction(6 - k, 6), rng)
    def prob2():
        r, b = rng.randint(2, 9), rng.randint(2, 9)
        return _frac("MATH", "Probability", "MEDIUM", f"A bag contains {r} red and {b} blue balls. One ball is drawn at random. What is the probability that it is red?", Fraction(r, r + b), rng)
    def prob3():
        n = rng.randint(4, 7)
        return _numeric("MATH", "Probability", "MEDIUM", f"In how many ways can {n} distinct books be arranged on a shelf?", math.factorial(n), "", rng)
    return [algebra1, algebra2, algebra3, calc1, calc2, calc3, prob1, prob2, prob3]


def t_phy(rng):
    def kin1():
        a, t = rng.randint(2, 9), rng.randint(2, 12)
        return _numeric("PHY", "Kinematics", "EASY", f"A car starts from rest and accelerates uniformly at {a} m/s^2 for {t} s. What is its final velocity?", a * t, " m/s", rng)
    def kin2():
        u, a, t = rng.randint(2, 20), rng.choice([2, 4, 6]), rng.randint(2, 10)
        return _numeric("PHY", "Kinematics", "HARD", f"A body moving at {u} m/s accelerates at {a} m/s^2 for {t} s. How far does it travel in this time?", u * t + a * t * t // 2, " m", rng)
    def kin3():
        t = rng.randint(2, 9)
        return _numeric("PHY", "Kinematics", "MEDIUM", f"A stone is dropped from rest. Taking g = 10 m/s^2, what is its speed after {t} s?", 10 * t, " m/s", rng)
    def el1():
        r = rng.choice([2, 4, 5, 10, 20]); i = rng.randint(1, 6)
        return _numeric("PHY", "Electricity", "EASY", f"A resistor of {r} ohm is connected across a {r * i} V battery. What current flows through it?", i, " A", rng)
    def el2():
        a, b = rng.randint(2, 30), rng.randint(2, 30)
        return _numeric("PHY", "Electricity", "EASY", f"Two resistors of {a} ohm and {b} ohm are connected in series. What is the equivalent resistance?", a + b, " ohm", rng)
    def el3():
        p, h = rng.choice([40, 60, 100, 150, 500, 1000]), rng.randint(2, 12)
        return _numeric("PHY", "Electricity", "MEDIUM", f"A {p} W appliance runs for {h} hours. How much energy does it consume in watt-hours?", p * h, " Wh", rng)
    def op1():
        n = rng.choice([1.5, 2.0, 1.25, 1.6, 3.0])
        return _numeric("PHY", "Optics", "MEDIUM", f"The refractive index of a medium is {n}. If the speed of light in vacuum is 3 x 10^8 m/s, what is the speed of light in the medium?", 3 / n, " x 10^8 m/s", rng)
    def op2():
        f = rng.choice([10, 20, 25, 50, 4, 5])
        return _numeric("PHY", "Optics", "MEDIUM", f"A convex lens has a focal length of {f} cm. What is its power in dioptres?", 100 / f, " D", rng)
    def op3():
        i = rng.choice([10, 20, 30, 40, 45, 60])
        return _numeric("PHY", "Optics", "EASY", f"A ray of light is incident on a plane mirror at {i} degrees to the normal. What is the angle of reflection?", i, " degrees", rng)
    return [kin1, kin2, kin3, el1, el2, el3, op1, op2, op3]


_SUBS = {"NaCl": 58, "H2O": 18, "CO2": 44, "NaOH": 40, "CaCO3": 100, "HCl": 36}
_ELEM = {"Hydrogen": (1, "H"), "Helium": (2, "He"), "Lithium": (3, "Li"), "Carbon": (6, "C"), "Nitrogen": (7, "N"), "Oxygen": (8, "O"),
         "Neon": (10, "Ne"), "Sodium": (11, "Na"), "Magnesium": (12, "Mg"), "Aluminium": (13, "Al"), "Silicon": (14, "Si"),
         "Chlorine": (17, "Cl"), "Argon": (18, "Ar"), "Potassium": (19, "K"), "Calcium": (20, "Ca")}


def t_chem(rng):
    def st1():
        s = rng.choice(list(_SUBS)); M = _SUBS[s]; k = rng.choice([1, 2, 4, 5, 10])
        return _numeric("CHEM", "Stoichiometry", "MEDIUM", f"How many moles are present in {M * k // 2 if k % 2 == 0 else M * k} g of {s}? (Molar mass {M} g/mol)",
                        (M * k // 2 if k % 2 == 0 else M * k) / M, " mol", rng)
    def st2():
        s = rng.choice(list(_SUBS)); M = _SUBS[s]; n = rng.randint(2, 6)
        return _numeric("CHEM", "Stoichiometry", "EASY", f"What is the mass of {n} mol of {s}? (Molar mass {M} g/mol)", n * M, " g", rng)
    def st3():
        n = rng.randint(2, 9)
        return _numeric("CHEM", "Stoichiometry", "MEDIUM", f"In the reaction 2H2 + O2 -> 2H2O, how many moles of water are formed from {n} mol of H2?", n, " mol", rng)
    def ab1():
        k = rng.randint(1, 6)
        return _numeric("CHEM", "Acids and Bases", "EASY", f"What is the pH of a solution with [H+] = 1 x 10^-{k} mol/L?", k, "", rng)
    def ab2():
        k = rng.randint(2, 6)
        return _numeric("CHEM", "Acids and Bases", "MEDIUM", f"What is the pH of a solution with [OH-] = 1 x 10^-{k} mol/L at 25 C?", 14 - k, "", rng)
    def pt1():
        e = rng.choice(list(_ELEM))
        others = [str(v[0]) for k, v in _ELEM.items() if k != e]; rng.shuffle(others)
        return _mk("CHEM", "Periodic Table", "EASY", f"What is the atomic number of {e}?", str(_ELEM[e][0]), [o for o in others if o != str(_ELEM[e][0])][:3], rng)
    def pt2():
        e = rng.choice(list(_ELEM)); sym = _ELEM[e][1]
        others = [k for k in _ELEM if k != e]; rng.shuffle(others)
        return _mk("CHEM", "Periodic Table", "MEDIUM", f"Which element has the symbol {sym}?", e, others[:3], rng)
    return [st1, st2, st3, ab1, ab2, pt1, pt2]


def t_cs(rng):
    def ds1():
        n = rng.randint(5, 20); m = rng.randint(1, n - 1)
        return _numeric("CS", "Data Structures", "EASY", f"A stack is initially empty. After pushing {n} elements and popping {m} elements, how many elements remain?", n - m, "", rng)
    def ds2():
        n = rng.randint(3, 8)
        return _numeric("CS", "Data Structures", "MEDIUM", f"A complete binary tree has {n} levels (the root is at level 1). What is the maximum number of nodes it can contain?", 2 ** n - 1, "", rng)
    def al1():
        n = rng.choice([16, 32, 64, 100, 128, 500, 1000, 1024])
        return _numeric("CS", "Algorithms", "HARD", f"Binary search on a sorted array of {n} elements needs at most how many comparisons?", math.floor(math.log2(n)) + 1, "", rng)
    def al2():
        n = rng.randint(10, 400)
        return _numeric("CS", "Algorithms", "EASY", f"How many comparisons does a linear search make in the worst case on {n} elements?", n, "", rng)
    def db1():
        a, b = rng.randint(3, 40), rng.randint(3, 40)
        return _numeric("CS", "Databases", "MEDIUM", f"A table has {a} rows and another has {b} rows. How many rows does their CROSS JOIN produce?", a * b, "", rng)
    def db2():
        n, k = rng.randint(50, 500), rng.randint(2, 40)
        return _numeric("CS", "Databases", "EASY", f"A relation R has {n} tuples. How many rows does SELECT * FROM R LIMIT {k} return?", k, "", rng)
    return [ds1, ds2, al1, al2, db1, db2]


CONCEPTS = [  # (subject, topic, difficulty, question, correct, distractors)
    ("CS", "Data Structures", "EASY", "Which data structure follows the Last In First Out (LIFO) principle?", "Stack", ["Queue", "Array", "Heap"]),
    ("CS", "Data Structures", "EASY", "Which data structure follows the First In First Out (FIFO) principle?", "Queue", ["Stack", "Tree", "Graph"]),
    ("CS", "Data Structures", "MEDIUM", "What is the average case time complexity of lookup in a hash table?", "O(1)", ["O(n)", "O(log n)", "O(n^2)"]),
    ("CS", "Data Structures", "MEDIUM", "What is the time complexity of inserting at the head of a singly linked list?", "O(1)", ["O(n)", "O(log n)", "O(n log n)"]),
    ("CS", "Data Structures", "MEDIUM", "Which traversal of a binary search tree visits keys in sorted order?", "Inorder", ["Preorder", "Postorder", "Level order"]),
    ("CS", "Algorithms", "EASY", "What is the worst case time complexity of bubble sort?", "O(n^2)", ["O(n)", "O(n log n)", "O(log n)"]),
    ("CS", "Algorithms", "MEDIUM", "What is the average case time complexity of merge sort?", "O(n log n)", ["O(n)", "O(n^2)", "O(log n)"]),
    ("CS", "Algorithms", "HARD", "Which algorithm technique solves a problem by combining solutions of overlapping subproblems?", "Dynamic programming", ["Greedy method", "Brute force", "Backtracking"]),
    ("CS", "Algorithms", "HARD", "Which algorithm finds shortest paths from one source in a graph with non negative weights?", "Dijkstra's algorithm", ["Kruskal's algorithm", "Prim's algorithm", "Depth first search"]),
    ("CS", "Databases", "EASY", "Which SQL clause filters groups after GROUP BY?", "HAVING", ["WHERE", "ORDER BY", "LIMIT"]),
    ("CS", "Databases", "MEDIUM", "Which normal form removes transitive dependencies?", "Third normal form", ["First normal form", "Second normal form", "Fourth normal form"]),
    ("CS", "Databases", "EASY", "What does the I in ACID stand for?", "Isolation", ["Integrity", "Indexing", "Inheritance"]),
    ("CS", "Databases", "EASY", "Which key uniquely identifies each row of a table?", "Primary key", ["Foreign key", "Candidate view", "Alternate index"]),
    ("CS", "Databases", "MEDIUM", "Which SQL join returns all rows from both tables with NULLs for non matches?", "FULL OUTER JOIN", ["INNER JOIN", "CROSS JOIN", "LEFT JOIN"]),
    ("CS", "Databases", "HARD", "Which SQL command removes all rows quickly without logging individual row deletions?", "TRUNCATE", ["DELETE", "DROP ROW", "REMOVE"]),
    ("PHY", "Optics", "EASY", "Which phenomenon causes a rainbow?", "Dispersion", ["Diffraction", "Polarisation", "Interference"]),
    ("PHY", "Optics", "MEDIUM", "Which type of lens is used to correct short sightedness (myopia)?", "Concave lens", ["Convex lens", "Cylindrical lens", "Plano lens"]),
    ("PHY", "Electricity", "EASY", "What is the SI unit of electric charge?", "Coulomb", ["Ampere", "Volt", "Ohm"]),
    ("PHY", "Kinematics", "EASY", "What does the slope of a velocity time graph represent?", "Acceleration", ["Displacement", "Distance", "Jerk"]),
    ("CHEM", "Acids and Bases", "EASY", "What is the pH of pure water at 25 C?", "7", ["0", "14", "1"]),
    ("CHEM", "Acids and Bases", "MEDIUM", "Which of these is a strong acid?", "Hydrochloric acid", ["Acetic acid", "Carbonic acid", "Citric acid"]),
    ("CHEM", "Periodic Table", "EASY", "Which of the following is a noble gas?", "Argon", ["Oxygen", "Chlorine", "Sodium"]),
    ("CHEM", "Periodic Table", "MEDIUM", "Which group of the periodic table contains the alkali metals?", "Group 1", ["Group 2", "Group 17", "Group 18"]),
    ("CHEM", "Periodic Table", "EASY", "Which element is a halogen?", "Chlorine", ["Neon", "Sodium", "Carbon"]),
    ("MATH", "Probability", "EASY", "Which branch of mathematics studies the probability of events?", "Probability theory", ["Number theory", "Topology", "Graph theory"]),
]


def build_bank(rng: random.Random, per_topic: int = 11) -> list[dict]:
    builders = t_math(rng) + t_phy(rng) + t_chem(rng) + t_cs(rng)
    by_topic: dict[str, list] = {}
    for b in builders:
        topic = b.__code__.co_names  # not used; topic is discovered from output
    seen, bank = set(), []
    counts: dict[tuple, int] = {}
    for s, t, d, q, c, o in CONCEPTS:
        qd = _mk(s, t, d, q, c, o, rng)
        bank.append(qd); seen.add(q); counts[(s, t)] = counts.get((s, t), 0) + 1
    topics = {(s, t) for s, t in [("MATH", "Algebra"), ("MATH", "Calculus"), ("MATH", "Probability"), ("PHY", "Kinematics"), ("PHY", "Electricity"),
                                   ("PHY", "Optics"), ("CHEM", "Stoichiometry"), ("CHEM", "Acids and Bases"), ("CHEM", "Periodic Table"),
                                   ("CS", "Data Structures"), ("CS", "Algorithms"), ("CS", "Databases")]}
    guard = 0
    while any(counts.get(k, 0) < per_topic for k in topics) and guard < 4000:
        guard += 1
        qd = rng.choice(builders)()
        key = (qd["subject"], qd["topic"])
        if qd["text"] in seen or counts.get(key, 0) >= per_topic:
            continue
        seen.add(qd["text"]); counts[key] = counts.get(key, 0) + 1; bank.append(qd)
    return bank
