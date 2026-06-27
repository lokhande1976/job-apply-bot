from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    anthropic_api_key: str = ""
    naukri_email: str = ""
    naukri_password: str = ""
    instahyre_email: str = ""
    instahyre_password: str = ""

    app_secret_key: str = "dev-secret-change-in-prod"
    database_url: str = "sqlite+aiosqlite:////app/data/job_bot.db"
    upload_dir: str = "/app/uploads"
    log_level: str = "INFO"

    port: int = 8000
    headless: bool = True
    browser_timeout: int = 30000

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()

Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
Path("/app/data").mkdir(parents=True, exist_ok=True)
