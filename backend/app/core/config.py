from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PZ_", env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    db_name: str = "paperzero"
    db_host: str = "localhost"
    db_port: int = 5432
    app_user: str = "paperzero_app"          # LOGIN role used by the API (NOINHERIT)
    app_password: str = "app_dev_pw"
    owner_user: str = "paperzero_owner"      # used only by migrations / seeding / tests
    owner_password: str = "owner_dev_pw"

    jwt_secret: str = "dev-only-change-me-jwt-secret-0123456789abcdef"
    jwt_ttl_minutes: int = 120
    master_key: str = "dev-only-change-me-master-key"   # derives the Fernet key that seals answer keys / seeds
    keystore_dir: Path = BACKEND_DIR / ".keystore"      # SIMULATED hardware custody of private keys & key shares
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    dev_biometric_adapter: bool = True                  # simulated palm-vein verification (no real biometrics)

    @property
    def app_url(self) -> str:
        return f"postgresql+psycopg://{self.app_user}:{self.app_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def owner_url(self) -> str:
        return f"postgresql+psycopg://{self.owner_user}:{self.owner_password}@{self.db_host}:{self.db_port}/{self.db_name}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
