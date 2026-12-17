from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


WORKSPACE_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(WORKSPACE_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    aquila_env: str = Field(default="development", alias="AQUILA_ENV")
    aquila_host: str = Field(default="127.0.0.1", alias="AQUILA_HOST")
    aquila_port: int = Field(default=8000, alias="AQUILA_PORT")

    database_url: str = Field(
        default="postgresql+psycopg://aquila:CHANGE_ME@127.0.0.1:5432/aquila",
        alias="DATABASE_URL",
    )
    aquila_allow_sqlite_fallback: bool = Field(
        default=True,
        alias="AQUILA_ALLOW_SQLITE_FALLBACK",
    )
    sqlite_fallback_url: str | None = Field(default=None, alias="SQLITE_FALLBACK_URL")
    data_root: str = Field(default=str(WORKSPACE_ROOT / "data"), alias="DATA_ROOT")

    openbb_base_url: str = Field(default="http://127.0.0.1:6900", alias="OPENBB_BASE_URL")
    openbb_python_exe: str = Field(
        default="C:/Users/29644/OpenBB/conda/envs/openbb/python.exe",
        alias="OPENBB_PYTHON_EXE",
    )
    metabase_base_url: str = Field(default="http://127.0.0.1:3000", alias="METABASE_BASE_URL")
    metabase_embed_secret: str = Field(default="", alias="METABASE_EMBED_SECRET")

    qlib_python_exe: str = Field(
        default="D:/QLDownload/anaconda/envs/qlib/python.exe",
        alias="QLIB_PYTHON_EXE",
    )
    qlib_data_dir: str = Field(
        default="C:/Users/29644/.qlib/qlib_data/us_data",
        alias="QLIB_DATA_DIR",
    )

    tradingagents_python_exe: str = Field(
        default="D:/QLDownload/anaconda/envs/tradingagents/python.exe",
        alias="TRADINGAGENTS_PYTHON_EXE",
    )
    tradingagents_cli_exe: str = Field(
        default="D:/QLDownload/anaconda/envs/tradingagents/Scripts/tradingagents.exe",
        alias="TRADINGAGENTS_CLI_EXE",
    )

    knowledge_os_python_exe: str = Field(
        default="D:/QLDownload/anaconda/envs/knowledge-os/python.exe",
        alias="KNOWLEDGE_OS_PYTHON_EXE",
    )
    obsidian_vault_path: str = Field(
        default="D:/Economics-Finance",
        alias="OBSIDIAN_VAULT_PATH",
    )
    knime_workspace_path: str = Field(
        default="C:/Users/29644/knime-workspace",
        alias="KNIME_WORKSPACE_PATH",
    )
    moomoo_opend_host: str = Field(default="127.0.0.1", alias="MOOMOO_OPEND_HOST")
    moomoo_opend_port: int = Field(default=11111, alias="MOOMOO_OPEND_PORT")

    sec_user_agent: str = Field(
        default="AQUILA-Research-Workstation research@aquila-local.dev",
        alias="SEC_USER_AGENT",
    )
    fred_api_key: str = Field(default="", alias="FRED_API_KEY")

    ai_provider: str = Field(default="gemini", alias="AI_PROVIDER")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_model: str = Field(default="gemini-4-hydrogen", alias="GEMINI_MODEL")
    gemini_api_base: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta",
        alias="GEMINI_API_BASE",
    )
    ai_api_base: str = Field(default="", alias="AI_API_BASE")
    ai_api_key: str = Field(default="", alias="AI_API_KEY")
    ai_model: str = Field(default="deepseek-chat", alias="AI_MODEL")

    @property
    def resolved_data_root(self) -> Path:
        raw = Path(self.data_root)
        path = raw if raw.is_absolute() else (WORKSPACE_ROOT / raw).resolve()
        path.mkdir(parents=True, exist_ok=True)
        for sub in (
            "bronze/sec",
            "bronze/fred",
            "bronze/market",
            "bronze/openbb",
            "silver/securities",
            "silver/daily_bars",
            "silver/fundamentals",
            "silver/corporate_actions",
            "silver/macro",
            "gold/factors",
            "gold/feature_matrices",
            "gold/research_datasets",
            "artifacts/models",
            "artifacts/predictions",
            "artifacts/backtests",
            "artifacts/reports",
        ):
            (path / sub).mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_sqlite_url(self) -> str:
        if self.sqlite_fallback_url:
            if self.sqlite_fallback_url.startswith("sqlite:///"):
                rel = self.sqlite_fallback_url.removeprefix("sqlite:///")
                p = Path(rel)
                if not p.is_absolute():
                    p = (WORKSPACE_ROOT / p).resolve()
                p.parent.mkdir(parents=True, exist_ok=True)
                return f"sqlite:///{p.as_posix()}"
            return self.sqlite_fallback_url
        db_file = self.resolved_data_root / "aquila_local.sqlite3"
        return f"sqlite:///{db_file.as_posix()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
