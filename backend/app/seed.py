"""Synthetic demo data for PaperZero (everything fictional). Run:  python -m app.seed [--reset]

The seed drives the SAME services / stored functions the API uses, so every hash, signature, randomisation
record and audit-chain link is genuine. A trusted seeding session (session_user = paperzero_owner) may back-date
the database clock (pz_now()) so dashboards show 60 days of history.
"""
import argparse, json, random, secrets, sys
from datetime import datetime, timedelta, timezone
from sqlalchemy import text
from app.core.config import get_settings
from app.core.demo_accounts import demo_password
from app.core.permissions import Ctx, Principal
from app.core.security import hash_password, generate_identity, unseal, sha256_hex
from app.db.session import tx, rows, one, scalar, reset_engines
from app.seed_data.question_bank import build_bank
from app.services import question_service as qs, review_service as rs, paper_generation_service as pg, authorization_service as az
from app.services import authentication, exposure_service
from app.ai import quality, ambiguity

T0 = datetime.now(timezone.utc)

# (username, full name, institution code, roles)
USERS = [
    ("admin", "Aarav Menon", "NIT", ["ADMIN"]),
    ("auth1", "Ishita Verma", "RUS", ["EXAM_AUTHORITY"]),
    ("auth2", "Kabir Sethi", "MSU", ["EXAM_AUTHORITY"]),
    ("setter1", "Meera Iyer", "NIT", ["SETTER"]),
    ("setter2", "Rohan Das", "RUS", ["SETTER"]),
    ("setter3", "Tanvi Joshi", "EPC", ["SETTER"]),
    ("setter4", "Nikhil Rao", "LAE", ["SETTER", "REVIEWER"]),
    ("setter5", "Sara Qureshi", "HIA", ["SETTER", "REVIEWER"]),
    ("reviewer1", "Vikram Nair", "NIT", ["REVIEWER"]),
    ("reviewer2", "Anaya Bose", "RUS", ["REVIEWER"]),
    ("reviewer3", "Dev Malhotra", "EPC", ["REVIEWER"]),
    ("reviewer4", "Pooja Kulkarni", "LAE", ["REVIEWER"]),
    ("reviewer5", "Arjun Pillai", "HIA", ["REVIEWER"]),
    ("reviewer6", "Neha Chopra", "MSU", ["REVIEWER"]),
    ("reviewer7", "Samir Khan", "MSU", ["REVIEWER"]),
    ("reviewer8", "Latika Shah", "NIT", ["REVIEWER"]),
    ("auditor1", "Harini Subramanian", "MSU", ["AUDITOR"]),
    ("auditor2", "Omar Farouk", "RUS", ["AUDITOR"]),
    ("release1", "Dr. Leela Krishnan", "NIT", ["RELEASE_AUTHORITY"]),
    ("release2", "Dr. Ramesh Patel", "RUS", ["RELEASE_AUTHORITY"]),
    ("release3", "Dr. Farah Siddiqui", "EPC", ["RELEASE_AUTHORITY"]),
    ("release4", "Dr. Joseph Mathew", "HIA", ["RELEASE_AUTHORITY"]),
]
SETTER_FOR_SUBJECT = {"MATH": "setter1", "PHY": "setter2", "CHEM": "setter3", "CS": "setter4"}


class Seeder:
    def __init__(self, conn, rng: random.Random):
        self.c, self.rng = conn, rng
        self.uid: dict[str, int] = {}
        self.name: dict[int, str] = {}
        self.ip: dict[int, str] = {}
        self.clock = T0

    # ---- clock
    def at(self, days: float = 0, hours: float = 0, minutes: float = 0):
        self.clock = T0 + timedelta(days=days, hours=hours, minutes=minutes)
        self.c.execute(text("SELECT set_config('paperzero.seed_clock', :t, false)"), {"t": self.clock.isoformat()})

    def tick(self, minutes: float):
        self.clock += timedelta(minutes=minutes)
        self.c.execute(text("SELECT set_config('paperzero.seed_clock', :t, false)"), {"t": self.clock.isoformat()})

    def ctx(self, username: str, role: str = "paperzero_owner") -> Ctx:
        u = self.uid[username]
        return Ctx(Principal(u, username, self.name[u], [], "", self.ip.get(u)), self.c, role)

    # ---- users
    def users(self):
        inst = {r["code"]: r["id"] for r in rows(self.c, "SELECT id, code FROM institutions")}
        for i, (un, fn, ic, roles) in enumerate(USERS):
            pub, fp = generate_identity(900000 + i)       # temp key id, renamed after id known
            uid = scalar(self.c, "SELECT create_user(:u,:e,:n,:h,:i,CAST(:r AS text[]),:pk,:fp,NULL)", u=un, e=f"{un}@paperzero.example", n=fn,
                         h=hash_password(demo_password(un)), i=inst[ic], r=roles, pk=pub, fp=fp)
            from app.core.security import _keydir
            (_keydir() / f"{900000 + i}.pem").replace(_keydir() / f"{uid}.pem")
            self.uid[un], self.name[uid], self.ip[uid] = uid, fn, f"10.20.{i}.{10 + i}"
        # declared relationships (conflicts of interest)
        for a, b, t in [("setter1", "reviewer3", "CO_AUTHOR"), ("setter2", "reviewer6", "SAME_LAB"), ("reviewer2", "reviewer5", "DECLARED_CONFLICT"),
                        ("setter3", "reviewer1", "FAMILY")]:
            scalar(self.c, "SELECT add_reviewer_relationship(:a,:b,:t)", a=self.uid[a], b=self.uid[b], t=t)

    def sessions(self):
        """Realistic login history incl. a device change and failed logins (via the real auth service)."""
        pass

    # ---- questions
    def view(self, username: str, qid: int, vid: int | None = None, typ: str = "VIEW_CONTENT"):
        u = self.uid[username]
        scalar(self.c, "SELECT record_question_access(:q,:v,:u,:t,NULL,:ip,:d)", q=qid, v=vid, u=u, t=typ, ip=self.ip[u], d=self.rng.randint(8000, 90000))

    def create(self, item: dict, username: str, subj: dict, topic: dict) -> int:
        ctx = self.ctx(username)
        data = {"subject_id": subj[item["subject"]], "topic_id": topic[(item["subject"], item["topic"])], "question_text": item["text"], "question_type": "MCQ_SINGLE",
                "difficulty": item["difficulty"], "marks": item["marks"], "negative_marks": round(item["marks"] * 0.25, 2), "language": "en",
                "options": [{"label": o["label"], "text": o["text"]} for o in item["options"]], "correct_label": item["correct"],
                "tags": [item["subject"].lower(), item["topic"].lower().replace(" ", "-"), item["difficulty"].lower()]}
        return qs.create_question(ctx, data), data

    def submit_and_verify(self, qid: int, username: str):
        u = self.uid[username]
        scalar(self.c, "SELECT submit_question(:q,:u)", q=qid, u=u)      # includes identity verification

    def assess_quality(self, qid: int, data: dict):
        vid = scalar(self.c, "SELECT id FROM question_versions WHERE question_id=:q ORDER BY version_no DESC LIMIT 1", q=qid)
        opts = [{"label": o["label"], "option_text": o["text"]} for o in data["options"]]
        a = quality.assess(data["question_text"], opts, data["difficulty"])
        scalar(self.c, "SELECT set_quality_score(:q,CAST(:s AS numeric))", q=qid, s=a["quality_score"])
        self.c.execute(text("SELECT record_ai_finding(:v,'QUALITY',:vd,CAST(:d AS jsonb))"),
                       {"v": vid, "vd": "OK" if a["quality_score"] >= 70 else "FLAG", "d": json.dumps({"score": a["quality_score"], "notes": a["notes"], "difficulty": a["difficulty_estimate"]})})

    def assign_manual(self, qid: int, forced: list[str]):
        """Administrator override (non-random) - used to plant a detectable collusion-like overlap."""
        elig = rs.eligible_reviewers(self.c, qid)
        ids = [self.uid[f] for f in forced if self.uid[f] in elig]
        rest = [e for e in elig if e not in ids]
        self.rng.shuffle(rest)
        chosen = (ids + rest)[:3]
        stages = ["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"]
        asg = [{"stage": s, "reviewer_id": r} for s, r in zip(stages, chosen)]
        scalar(self.c, "SELECT assign_reviewers(:q,CAST(:a AS jsonb),NULL,:u,7,1)", q=qid, a=json.dumps(asg), u=self.uid["admin"])

    def run_reviews(self, qid: int, decisions: list[str], note: str = ""):
        """Walk through stages; decisions[i] in APPROVE|REJECT|REQUEST_CHANGES for stage i (stop after non-approve)."""
        cx = self.ctx("admin")
        for dec in decisions:
            a = one(self.c, """SELECT a.id, a.reviewer_id, a.stage, c.version_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id
                               JOIN questions q ON q.id=c.question_id WHERE c.question_id=:q AND a.status='ASSIGNED' AND a.stage=q.status""", q=qid)
            if not a:
                break
            uname = next(k for k, v in self.uid.items() if v == a["reviewer_id"])
            self.tick(self.rng.randint(120, 1500))
            self.view(uname, qid, a["version_id"])
            if self.rng.random() < 0.35: self.view(uname, qid, a["version_id"])
            if a["stage"] in ("TECHNICAL_REVIEW", "SUBJECT_REVIEW") and self.rng.random() < 0.7:
                self.tick(2); self.view(uname, qid, a["version_id"], "VIEW_ANSWER")
            self.tick(self.rng.randint(5, 60))
            c = self.ctx(uname)
            comments = {"APPROVE": self.rng.choice(["Wording is precise; the key is correct.", "Checked independently - consistent.", "Difficulty is appropriate for the stated level.", "No issues found."]),
                        "REJECT": "Not suitable for the examination.", "REQUEST_CHANGES": "Please clarify the stem and re-submit."}[dec]
            rs.submit(c, a["id"], dec, comments, "Question is ambiguous / key disputed" if dec == "REJECT" else None, "Reviewed against syllabus" if dec == "APPROVE" else None)

    # ---- the question pipeline
    def pipeline(self):
        subj = {r["code"]: r["id"] for r in rows(self.c, "SELECT id, code FROM subjects")}
        topic = {(r["scode"], r["name"]): r["id"] for r in rows(self.c, "SELECT t.id, t.name, s.code AS scode FROM topics t JOIN subjects s ON s.id=t.subject_id")}
        bank = build_bank(self.rng, per_topic=11)
        self.rng.shuffle(bank)
        # plant ONE question whose official key is wrong (demonstrates independent-solver flagging)
        planted = next(b for b in bank if b["subject"] == "MATH" and b["topic"] == "Algebra" and b["text"].startswith(("Solve", "Find x", "Determine")))
        wrong = next(o["label"] for o in planted["options"] if o["label"] != planted["correct"])
        planted["correct"] = wrong
        self.planted_text = planted["text"]
        n = len(bank)
        plan = (["approve"] * 100 + ["reject"] * 6 + ["changes"] * 7 + ["inflight"] * 8 + ["draft"] * 6 + ["verified"] * 3)
        plan += ["approve"] * max(0, n - len(plan))
        plan = plan[:n]; self.rng.shuffle(plan)
        qinfo = []
        # Phase A: authoring (days -58 .. -34)
        for i, (item, outcome) in enumerate(zip(bank, plan)):
            uname = SETTER_FOR_SUBJECT[item["subject"]] if self.rng.random() < 0.85 else "setter5"
            self.at(days=-58 + 24 * i / n, hours=self.rng.randint(8, 18), minutes=self.rng.randint(0, 59))
            qid, data = self.create(item, uname, subj, topic)
            self.view(uname, qid, None, "VIEW_CONTENT")
            if outcome != "draft":
                self.tick(self.rng.randint(10, 600)); self.submit_and_verify(qid, uname)
            self.assess_quality(qid, data)
            qinfo.append({"qid": qid, "item": item, "data": data, "outcome": outcome, "setter": uname})
        # Phase B: reviews (days -33 .. -10)
        manual = [("reviewer3", "reviewer4")] * 6
        manual_idx = [q for q in qinfo if q["outcome"] == "approve" and q["setter"] in ("setter2", "setter5", "setter4")][:6]
        m_ids = {q["qid"] for q in manual_idx}
        recip = [q for q in qinfo if q["outcome"] == "approve" and q["setter"] in ("setter4", "setter5") and q["qid"] not in m_ids][:6]
        r_ids = {q["qid"] for q in recip}
        workable = [q for q in qinfo if q["outcome"] not in ("draft",)]
        for i, q in enumerate(workable):
            self.at(days=-33 + 23 * i / len(workable), hours=self.rng.randint(8, 18), minutes=self.rng.randint(0, 59))
            qid = q["qid"]
            if q["outcome"] == "verified":
                continue                                    # left IDENTITY_VERIFIED, unassigned (pending assignment)
            if qid in m_ids:
                self.assign_manual(qid, ["reviewer3", "reviewer4"])
            elif qid in r_ids:
                self.assign_manual(qid, ["setter5" if q["setter"] == "setter4" else "setter4"])
            else:
                rs.assign(self.ctx("admin"), qid, 1, 7)
            o = q["outcome"]
            if o in ("approve",): self.run_reviews(qid, ["APPROVE"] * 3)
            elif o == "reject": self.run_reviews(qid, ["APPROVE"] * self.rng.randint(0, 2) + ["REJECT"])
            elif o == "changes": self.run_reviews(qid, ["APPROVE"] * self.rng.randint(0, 2) + ["REQUEST_CHANGES"])
            elif o == "inflight": self.run_reviews(qid, ["APPROVE"] * self.rng.randint(0, 2))
        # Phase C: revisions (immutable new versions) -> resubmit -> approve
        self.at(days=-12)
        for q in qinfo:
            if q["outcome"] == "changes" and one(self.c, "SELECT 1 FROM questions WHERE id=:q AND status='REVISION_REQUIRED'", q=q["qid"]):
                self.tick(self.rng.randint(600, 3000))
                ctx = self.ctx(q["setter"]); d = dict(q["data"])
                d["question_text"] = d["question_text"] + " Answer using the data given."
                rv = scalar(self.c, "SELECT row_version FROM questions WHERE id=:q", q=q["qid"])
                d["expected_row_version"] = rv; d["change_note"] = "Clarified stem after reviewer feedback"
                qs.create_version(ctx, q["qid"], d)
                self.assess_quality(q["qid"], d)
                self.submit_and_verify(q["qid"], q["setter"])
                rs.assign(self.ctx("admin"), q["qid"], 1, 7)
                self.run_reviews(q["qid"], ["APPROVE"] * 3)
        return qinfo

    def vault_and_exposure(self, qinfo):
        # exposure scoring history at three points in time, then vault entry
        for day in (-9, -6):
            self.at(days=day); scalar(self.c, "SELECT refresh_all_exposure()")
        self.at(days=-5)
        for r in rows(self.c, "SELECT id FROM questions WHERE status='APPROVED' ORDER BY id"):
            scalar(self.c, "SELECT release_to_vault(:q,:u,false)", q=r["id"], u=self.uid["admin"])

    def outsiders(self, qid: int, n: int) -> list[str]:
        """Reviewers who are neither assigned to nor creators of the question (their access is genuinely out of scope)."""
        ok = rows(self.c, """SELECT u.username FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id AND r.code='REVIEWER'
                             WHERE u.id <> (SELECT creator_id FROM questions WHERE id=:q) AND u.username NOT IN ('reviewer5')
                               AND NOT EXISTS (SELECT 1 FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE c.question_id=:q AND a.reviewer_id=u.id)
                             ORDER BY u.username""", q=qid)
        return [o["username"] for o in ok][:n]

    def suspicious_activity(self):
        approved = rows(self.c, """SELECT q.id, v.id AS vid FROM questions q JOIN question_versions v ON v.question_id=q.id AND v.version_no=q.current_version_no
                                   WHERE q.status IN ('AVAILABLE_FOR_EXAMINATION','APPROVED') AND NOT q.is_canary ORDER BY q.id""")
        # (a) honeypot canary question + token, touched by reviewer7
        subj = scalar(self.c, "SELECT id FROM subjects WHERE code='CS'"); top = scalar(self.c, "SELECT id FROM topics WHERE name='Databases'")
        self.at(days=-8)
        ctx = self.ctx("setter4")
        d = {"subject_id": subj, "topic_id": top, "question_text": "INTERNAL DECOY - Which clause is used to rename a table column in SQL standard?", "question_type": "MCQ_SINGLE", "difficulty": "MEDIUM",
             "marks": 2, "negative_marks": 0.5, "language": "en", "options": [{"label": "A", "text": "RENAME COLUMN"}, {"label": "B", "text": "ALTER NAME"}, {"label": "C", "text": "MODIFY TABLE"}, {"label": "D", "text": "CHANGE ALL"}],
             "correct_label": "A", "tags": ["canary"]}
        cipher = __import__("app.core.security", fromlist=["seal"]).seal("A")
        h, sig = qs._hash_and_sig(ctx, d, cipher)
        cq = scalar(self.c, "SELECT create_question(:s,:t,:u,:txt,'MCQ_SINGLE','MEDIUM',2,0.5,'en',CAST(:o AS jsonb),:c,:h,:sig,CAST(:tags AS text[]),true)", s=subj, t=top, u=self.uid["setter4"],
                    txt=d["question_text"], o=qs._opts(d["options"]), c=cipher, h=h, sig=sig, tags=["canary"])
        cvid = scalar(self.c, "SELECT id FROM question_versions WHERE question_id=:q", q=cq)
        scalar(self.c, "SELECT issue_canary_token(:t,'HONEYPOT',:v,:q,NULL)", t="HP-" + secrets.token_hex(6), v=cvid, q=cq)
        # (b) targeted harassment of one question -> HIGH exposure; (c) heavily exposed question -> CRITICAL -> quarantine
        target_hi, target_crit = approved[10], approved[11]
        for k in range(4):                                  # out-of-scope probes spaced > 10 min (separate alerts)
            self.at(days=-4, hours=1 + k * 0.5)
            out = self.outsiders(target_hi["id"], 2)
            self.view(out[k % len(out)], target_hi["id"], target_hi["vid"])
        self.at(days=-4, hours=5)
        for k in range(30):                                 # in-scope heavy viewing by the actual reviewers
            a = rows(self.c, """SELECT a.reviewer_id FROM review_assignments a JOIN review_cycles c ON c.id=a.cycle_id WHERE c.question_id=:q AND a.status='COMPLETED'""", q=target_crit["id"])
            if a:
                uname = next(kk for kk, v in self.uid.items() if v == a[k % len(a)]["reviewer_id"])
                self.tick(3); self.view(uname, target_crit["id"], target_crit["vid"])
        for k in range(8):
            self.at(days=-3, hours=2 + k * 0.4)
            out = self.outsiders(target_crit["id"], 3)
            self.view(out[k % len(out)], target_crit["id"], target_crit["vid"])
        # (d) bulk harvesting burst: reviewer6 opens 150 questions in 10 minutes -> ACCESS_BURST
        self.at(days=-2, hours=3)
        for k in range(150):
            self.tick(4 / 60)
            q = approved[k % len(approved)]
            self.view("reviewer6", q["id"], q["vid"])
        self.at(days=-2, hours=3.4); self.view("reviewer7", cq, cvid)   # touches the honeypot
        # (e) scripted exploratory reads by admin (metadata only) - normal
        self.at(days=-1)
        for q in approved[:20]:
            self.tick(2); self.view("admin", q["id"], q["vid"], "VIEW_METADATA")
        # (f) leak: a watermark token issued to reviewer8 appears outside the platform
        qa = approved[40]
        self.at(days=-1, hours=6)
        tok = "WM-" + secrets.token_hex(6)
        scalar(self.c, "SELECT issue_canary_token(:t,'WATERMARK',:v,:q,:u)", t=tok, v=qa["vid"], q=qa["id"], u=self.uid["reviewer8"])
        scalar(self.c, "SELECT report_canary_leak(:t,CAST(:c AS jsonb),:u)", t=tok, c=json.dumps({"source": "paste-site monitoring (simulated)"}), u=self.uid["auditor1"])
        self.at(days=-1, hours=12); scalar(self.c, "SELECT refresh_all_exposure()")

    def auth_events(self):
        """Failed logins, lockout and device changes through the real authentication service (own connections)."""
        pass


def seed_logins():
    from app.core.config import get_settings
    for u in ("reviewer2",):
        for dev in ("laptop-A", "phone-B", "kiosk-C"):
            authentication.login(u, demo_password(u), "10.20.9.9" if dev != "laptop-A" else "10.20.1.1", dev, "office" if dev == "laptop-A" else "unknown")
    for _ in range(3):
        try: authentication.login("setter2", "wrong-password", "203.0.113.7", "unknown-browser", None)
        except Exception: pass
    for _ in range(5):
        try: authentication.login("reviewer5", "wrong-password", "203.0.113.9", "unknown-browser", None)
        except Exception: pass
    try: authentication.login("nobody", "x", "203.0.113.50", "scanner", None)
    except Exception: pass


def exams(sd: Seeder):
    c = sd.c
    subj = {r["code"]: r["id"] for r in rows(c, "SELECT id, code FROM subjects")}
    topics = rows(c, "SELECT t.id, t.name, s.code AS scode FROM topics t JOIN subjects s ON s.id=t.subject_id ORDER BY t.id")
    pool = pg.load_pool(c)
    diff = {d: sum(1 for p in pool if p["difficulty"] == d) for d in ("EASY", "MEDIUM", "HARD")}
    print("vault size", len(pool), "difficulty", diff)

    def make(name, days, nq, status_target, per_subject, dmix, neg=True, thr=3, pool_size=4, cand=8, tmin=2):
        marks = sum({"EASY": 1, "MEDIUM": 2, "HARD": 3}[d] * n for d, n in dmix.items())
        sd.at(days=days - 6)
        eid = scalar(c, "SELECT create_examination(:n,:d,:du,CAST(:tm AS numeric),:nq,:neg,60,:cand,:th,:ps,NULL,:u)", n=name, d=T0 + timedelta(days=days), du=120, tm=marks, nq=nq,
                     neg=neg, cand=cand, th=thr, ps=pool_size, u=sd.uid["auth1"])
        rules = [{"rule_type": "SUBJECT", "subject_id": subj[s], "required_count": n} for s, n in per_subject.items()]
        rules += [{"rule_type": "DIFFICULTY", "difficulty": d, "required_count": n} for d, n in dmix.items()]
        rules += [{"rule_type": "TOPIC", "topic_id": t["id"], "required_count": tmin} for t in topics if t["scode"] in per_subject]
        scalar(c, "SELECT set_blueprint(:e,CAST(:r AS jsonb),:u)", e=eid, r=json.dumps(rules), u=sd.uid["auth1"])
        return eid

    per40 = {"MATH": 10, "PHY": 10, "CHEM": 10, "CS": 10}
    ratio = {"EASY": 0.34, "MEDIUM": 0.46, "HARD": 0.20}
    mix40 = {"EASY": 14, "MEDIUM": 18, "HARD": 8}
    if diff["HARD"] < 12: mix40 = {"EASY": 16, "MEDIUM": 18, "HARD": 6}
    out = {}
    # E4 first: the planted wrong-key question is still in the pool, so some candidates get FLAGGED
    out["E4"] = make("Practice Test C - Mixed Aptitude", 20, 40, "CANDIDATES_GENERATED", per40, mix40)
    sd.at(days=-8); r = pg.generate_candidates(c, sd.uid["auth1"], out["E4"], 8)
    print("E4 candidates:", [(m["candidate_no"], m["status"]) for m in r["candidates"]])
    out["E1"] = make("National Science Aptitude Test 2026 - Mock A", -3, 40, "RELEASED", per40, mix40)
    sd.at(days=-7); r = pg.generate_candidates(c, sd.uid["auth1"], out["E1"], 8)
    print("E1 candidates:", [(m["candidate_no"], m["status"]) for m in r["candidates"]])
    out["E2"] = make("State Engineering Entrance - Mock B", 14, 30, "AUTHORIZED", {"MATH": 8, "PHY": 8, "CHEM": 7, "CS": 7}, {"EASY": 11, "MEDIUM": 13, "HARD": 6})
    sd.at(days=-6); r = pg.generate_candidates(c, sd.uid["auth2"], out["E2"], 6)
    print("E2 candidates:", [(m["candidate_no"], m["status"]) for m in r["candidates"]])
    out["E3"] = make("Regional Olympiad Screening Round", 30, 20, "FINAL_SELECTED", {"MATH": 5, "PHY": 5, "CHEM": 5, "CS": 5}, {"EASY": 7, "MEDIUM": 9, "HARD": 4}, thr=2, pool_size=3, cand=5, tmin=1)
    sd.at(days=-5); pg.generate_candidates(c, sd.uid["auth1"], out["E3"], 5)
    out["E5"] = make("Practice Test D - Draft", 45, 24, "DRAFT", {"MATH": 6, "PHY": 6, "CHEM": 6, "CS": 6}, {"EASY": 9, "MEDIUM": 10, "HARD": 5}, tmin=1)
    return out


def finish_exam_flows(sd: Seeder, ids: dict):
    """Final selection, threshold authorisations (SIMULATED palm-vein second factor) and release - committed step by step."""
    sd.at(days=-4, hours=2); pg.select_final(sd.c, sd.uid["auth1"], ids["E1"])
    sd.at(days=-4, hours=3); pg.select_final(sd.c, sd.uid["auth2"], ids["E2"])
    sd.at(days=-4, hours=4); pg.select_final(sd.c, sd.uid["auth1"], ids["E3"])


def authorizations(sd: Seeder, ids: dict):
    def auth(user, eid, hours):
        sd.at(days=-3, hours=hours)
        az.authorize(sd.ctx(user), eid, "APPROVE", f"SIMULATED-PALM-OK:{sd.uid[user]}")
    for i, u in enumerate(["release1", "release2", "release3"]):
        auth(u, ids["E1"], 1 + i)
    for i, u in enumerate(["release1", "release2", "release4"]):
        auth(u, ids["E2"], 5 + i)
    auth("release2", ids["E3"], 9)


def main(reset: bool):
    sys.path.insert(0, ".")
    if reset:
        from scripts.db_setup import setup
        setup(get_settings().db_name, True, verbose=False)
        reset_engines()
        import shutil
        shutil.rmtree(get_settings().keystore_dir, ignore_errors=True)
    rng = random.Random(20260511)
    with tx(kind="owner") as c:
        sd = Seeder(c, rng)
        sd.at(days=-60)
        sd.users()
        qinfo = sd.pipeline()
        sd.vault_and_exposure(qinfo)
        sd.suspicious_activity()
        saved_uid, saved_name, saved_ip = sd.uid, sd.name, sd.ip
        c.execute(text("SELECT seal_ledger_block()"))
    with tx(kind="owner") as c:
        sd2 = Seeder(c, rng); sd2.uid, sd2.name, sd2.ip = saved_uid, saved_name, saved_ip
        ids = exams(sd2)
        c.execute(text("SELECT seal_ledger_block()"))
    with tx(kind="owner") as c:
        sd3 = Seeder(c, rng); sd3.uid, sd3.name, sd3.ip = saved_uid, saved_name, saved_ip
        finish_exam_flows(sd3, ids)
    with tx(kind="owner") as c:
        sd4 = Seeder(c, rng); sd4.uid, sd4.name, sd4.ip = saved_uid, saved_name, saved_ip
        authorizations(sd4, ids)
    with tx(kind="owner") as c:
        sd5 = Seeder(c, rng); sd5.uid, sd5.name, sd5.ip = saved_uid, saved_name, saved_ip
        sd5.at(days=-2, hours=3)
        res = az.execute(sd5.ctx("release1"), ids["E1"])
        print("E1 release:", res)
        c.execute(text("SELECT seal_ledger_block()"))
    seed_logins()
    with tx(kind="owner") as c:
        c.execute(text("SELECT set_config('paperzero.seed_clock','',false)"))
        c.execute(text("SELECT refresh_materialized_views()"))
        c.execute(text("SELECT seal_ledger_block()"))
        c.execute(text("ANALYZE"))
        print(one(c, "SELECT * FROM verify_audit_chain()"))
        print("tables:", rows(c, "SELECT status, count(*) FROM questions GROUP BY 1 ORDER BY 2 DESC"))
        print("exams:", rows(c, "SELECT name, status FROM examinations ORDER BY id"))
    print("seed complete. Demo passwords: backend/app/core/demo_accounts.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--reset", action="store_true"); a = ap.parse_args()
    main(a.reset)
