"""App settings, loaded from environment variables and the .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")

    model: str = Field(default="claude-haiku-5-5", alias="TASKLINK_MODEL")
    max_steps: int = Field(default=25, alias="TASKLINK_MAX_STEPS", ge=1, le=100)
    browser: Literal["chromium", "chrome", "chrome-profile"] = Field(
        default="chromium", alias="TASKLINK_BROWSER"
    )
    headless: bool = Field(default=True, alias="TASKLINK_HEADLESS")
    # Containers usually can't give Chrome its sandbox; the Docker image turns this on.
    chrome_no_sandbox: bool = Field(default=False, alias="TASKLINK_CHROME_NO_SANDBOX")
    base_url: str = Field(default="http://localhost:8000", alias="TASKLINK_BASE_URL")
    port: int = Field(default=8000, alias="TASKLINK_PORT")
    # Tunnels forward to this port only; everything arriving on it is treated as someone with a link.
    public_port: int = Field(default=8001, alias="TASKLINK_PUBLIC_PORT")
    # The address clients use. Empty: TaskLink asks a running ngrok (scripts/share.sh), then a cloudflared
    # quick tunnel, for the address of the tunnel that forwards to the public port.
    public_url: str = Field(default="", alias="TASKLINK_PUBLIC_URL")
    ngrok_api: str = Field(default="127.0.0.1:4040", alias="TASKLINK_NGROK_API")
    tunnel_metrics: str = Field(default="127.0.0.1:20241", alias="TASKLINK_TUNNEL_METRICS")

    database_url: str = Field(
        default=f"sqlite:///{ROOT_DIR / 'data' / 'tasklink.db'}", alias="TASKLINK_DATABASE_URL"
    )
    chrome_profile_dir: Path = Field(
        default=ROOT_DIR / "data" / "chrome-profile", alias="TASKLINK_CHROME_PROFILE_DIR"
    )

    logfire_token: str = Field(default="", alias="LOGFIRE_TOKEN")
    supermemory_api_key: str = Field(default="", alias="SUPERMEMORY_API_KEY")


@lru_cache
def get_settings() -> Settings:
    return Settings()
