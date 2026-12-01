"""Second-factor interface for high-stakes actions (release authorization).

DEVELOPMENT ADAPTER ONLY: DevPalmVeinAdapter returns a SIMULATED verification result. No biometric data is collected.
Production path: implement SecondFactor with a FIDO2/WebAuthn hardware key (HardwareKeyAdapter) and/or a certified
palm-vein reader SDK, returning a signed attestation that the authorisation service verifies.
"""
from typing import Protocol
from app.core.config import get_settings


class SecondFactor(Protocol):
    name: str
    def verify(self, user_id: int, proof: str | None) -> dict: ...


class DevPalmVeinAdapter:
    name = "SIMULATED-palm-vein"

    def verify(self, user_id: int, proof: str | None) -> dict:
        ok = proof == f"SIMULATED-PALM-OK:{user_id}"
        return {"verified": ok, "adapter": self.name, "simulated": True, "match_score": 0.99 if ok else 0.0}


class HardwareKeyAdapter:
    name = "hardware-key (not implemented)"

    def verify(self, user_id: int, proof: str | None) -> dict:
        raise NotImplementedError("Integrate WebAuthn/FIDO2 here; verify the assertion against security_credentials.public_key")


def get_second_factor() -> SecondFactor:
    return DevPalmVeinAdapter()
