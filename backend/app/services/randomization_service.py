"""Verifiable randomness: simulated multi-party commit-reveal + HMAC-DRBG sampling.

  1. Each party i draws secret s_i and publishes commitment C_i = SHA256(s_i)         (stored in DB)
  2. seed = SHA256(s_1 || s_2 || s_3);  seed hash H = SHA256(seed)                  (stored in DB)
  3. The seed + reveals are sealed (Fernet) in randomization_records.sealed_seed       (never returned by APIs)
  4. All selections are a pure function of (seed, ordered candidate list, parameters) => an authorised auditor
     can replay them and must obtain the recorded result.
SIMULATION NOTICE: the three 'parties' run inside this process; in production they are independent organisations
or hardware sources (e.g. drand/HSM). The interface and verification logic are what this prototype demonstrates.
"""
import hashlib, hmac, json, secrets
from sqlalchemy import text
from app.core.security import seal, unseal, sha256_hex
from app.db.session import system, one

PARTIES = ("system_csprng", "admin_witness", "auditor_witness")
STAGES = ["TECHNICAL_REVIEW", "SUBJECT_REVIEW", "DIFFICULTY_REVIEW"]
METHOD = "commit-reveal(3 parties, SHA-256) + HMAC-SHA256 DRBG Fisher-Yates"


class SeededRNG:
    def __init__(self, seed: bytes):
        self.seed, self.counter = seed, 0

    def _block(self) -> int:
        self.counter += 1
        return int.from_bytes(hmac.new(self.seed, self.counter.to_bytes(8, "big"), hashlib.sha256).digest(), "big")

    def below(self, n: int) -> int:
        limit = (1 << 256) - ((1 << 256) % n)           # rejection sampling => unbiased
        while True:
            v = self._block()
            if v < limit:
                return v % n

    def sample(self, population: list, k: int) -> list:
        pool = list(population)
        for i in range(k):
            j = i + self.below(len(pool) - i)
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:k]


def commit_reveal(fixed_seed: bytes | None = None) -> dict:
    reveals = {p: secrets.token_bytes(32) for p in PARTIES}
    commitments = {p: hashlib.sha256(v).hexdigest() for p, v in reveals.items()}
    seed = fixed_seed or hashlib.sha256(b"".join(reveals[p] for p in PARTIES)).digest()
    return {"seed": seed, "commitments": commitments, "reveals": {p: v.hex() for p, v in reveals.items()}, "fixed": fixed_seed is not None}


def pick_reviewers(candidates: list[int], required: int, seed: bytes) -> list[dict]:
    rng = SeededRNG(seed)
    chosen = rng.sample(sorted(candidates), required * len(STAGES))
    return [{"stage": STAGES[i // required], "reviewer_id": r} for i, r in enumerate(chosen)]


def pick_paper(candidates: list[int], seed: bytes) -> int:
    return sorted(candidates)[SeededRNG(seed).below(len(candidates))]


def record(conn, purpose: str, etype: str, eid: int | None, candidates: list[int], params: dict, user_id: int,
           fixed_seed: bytes | None = None) -> tuple[int, dict, dict]:
    """Draw randomness, compute the selection and persist the proof. Returns (record_id, result, secrets-free info)."""
    cr = commit_reveal(fixed_seed)
    if purpose == "REVIEWER_ASSIGNMENT":
        result = {"assignments": pick_reviewers(candidates, params["required"], cr["seed"])}
    elif purpose in ("FINAL_PAPER_SELECTION", "TEST"):
        result = {"selected_paper_id": pick_paper(candidates, cr["seed"])}
    else:
        raise ValueError(purpose)
    proof = {"params": params, "algorithm": METHOD, "parties": list(PARTIES), "fixed_seed_test_mode": cr["fixed"]}
    sealed = seal(json.dumps({"seed": cr["seed"].hex(), "reveals": cr["reveals"]}))
    rid = conn.execute(text("""SELECT record_randomization(:p,:et,:eid,:m,CAST(:c AS jsonb),:h,:s,CAST(:cand AS jsonb),
                               CAST(:r AS jsonb),CAST(:pr AS jsonb),:u)"""),
                       {"p": purpose, "et": etype, "eid": eid, "m": METHOD, "c": json.dumps(cr["commitments"]),
                        "h": sha256_hex(cr["seed"]), "s": sealed, "cand": json.dumps(candidates),
                        "r": json.dumps(result), "pr": json.dumps(proof), "u": user_id}).scalar()
    return rid, result, {"commitments": cr["commitments"], "seed_hash": sha256_hex(cr["seed"])}


def verify_record(record_id: int) -> dict:
    """AUDITOR operation: unseal the seed (system service), check commitments, replay and compare."""
    with system() as c:
        r = one(c, "SELECT * FROM randomization_records WHERE id=:i", i=record_id)
    if not r:
        return {"ok": False, "reason": "unknown record"}
    blob = json.loads(unseal(r["sealed_seed"]))
    seed = bytes.fromhex(blob["seed"])
    checks = {"seed_hash_matches": sha256_hex(seed) == r["combined_seed_hash"]}
    checks["commitments_match_reveals"] = all(hashlib.sha256(bytes.fromhex(blob["reveals"][p])).hexdigest() == r["commitments"][p] for p in r["commitments"])
    if not r["proof"].get("fixed_seed_test_mode"):
        checks["seed_is_hash_of_reveals"] = hashlib.sha256(b"".join(bytes.fromhex(blob["reveals"][p]) for p in PARTIES)).digest() == seed
    if r["purpose"] == "REVIEWER_ASSIGNMENT":
        replay = {"assignments": pick_reviewers(r["candidates"], r["proof"]["params"]["required"], seed)}
    else:
        replay = {"selected_paper_id": pick_paper(r["candidates"], seed)}
    checks["replay_matches_recorded_result"] = replay == r["result"]
    return {"ok": all(checks.values()), "checks": checks, "record_id": record_id, "purpose": r["purpose"],
            "method": r["method"], "note": "seed itself is never disclosed; only the verification outcome"}
