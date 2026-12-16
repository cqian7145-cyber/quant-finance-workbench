from __future__ import annotations

from pathlib import Path
import pytest

from adapters.knowledge_rag.obsidian_rag import export_markdown_to_obsidian
from app.core.config import Settings
from app.core.errors import AquilaError
from app.core.security import PROHIBITED_TRADING_PATTERNS, redact_secrets, validate_screener_rule
from app.db.session import DatabaseRuntime, initialize_database
from app.main import app
from app.services.ai_config_store import get_public_ai_status, mask_api_key, save_local_ai_config
from app.services.ai_research import ReadOnlyResearchToolbox
from app.services.seed_catalog import seed_reference_catalog


def test_zero_live_trading_endpoints_exist() -> None:
    registered_paths = [getattr(route, "path", "") for route in app.routes]
    for path in registered_paths:
        low = path.lower()
        for forbidden in PROHIBITED_TRADING_PATTERNS:
            assert forbidden not in low, f"Forbidden trading route detected: {path}"


def test_screener_sql_injection_and_whitelist_guards() -> None:
    # Arbitrary / non-whitelisted column rejected
    with pytest.raises(AquilaError) as e1:
        validate_screener_rule("1=1; DROP TABLE securities;--", "eq", 1)
    assert e1.value.code == "SCREENER_FIELD_NOT_ALLOWED"

    # Dangerous SQL keywords inside string value rejected
    with pytest.raises(AquilaError) as e2:
        validate_screener_rule("sector", "eq", "Technology'; DROP TABLE reference.securities--")
    assert e2.value.code == "SCREENER_INVALID_VALUE"

    # Type mismatch rejected
    with pytest.raises(AquilaError) as e3:
        validate_screener_rule("pe_ratio", "gt", "not_a_number")
    assert e3.value.code == "SCREENER_TYPE_MISMATCH"


def test_ai_toolbox_blocks_write_and_trading_calls_and_redacts_secrets(tmp_path: Path) -> None:
    db_file = tmp_path / "sec_test.sqlite3"
    rt = DatabaseRuntime()
    eng = rt.configure(url=f"sqlite:///{db_file.as_posix()}")
    initialize_database(eng)
    assert rt.session_factory is not None
    with rt.session_factory() as db:
        seed_reference_catalog(db)
        toolbox = ReadOnlyResearchToolbox(db=db, agent_run_id="run-test-1")
        for forbidden_tool in ("place_order", "transfer_funds", "execute_raw_sql", "delete_experiment"):
            with pytest.raises(AquilaError) as exc:
                toolbox.invoke(forbidden_tool)
            assert exc.value.code == "AI_PERMISSION_DENIED"
    eng.dispose()

    redacted = redact_secrets({"AI_API_KEY": "sk-secret-123", "symbol": "MSFT", "nested": {"token": "abc"}})
    assert redacted["AI_API_KEY"] == "***REDACTED***"
    assert redacted["nested"]["token"] == "***REDACTED***"
    assert redacted["symbol"] == "MSFT"


def test_obsidian_exporter_prevents_silent_overwrite(tmp_path: Path) -> None:
    vault = tmp_path / "MockVault"
    vault.mkdir()

    p1 = export_markdown_to_obsidian(
        vault_path=str(vault),
        filename="MSFT_Brief.md",
        markdown_content="# Version 1",
        subfolder="10-企业研究",
        overwrite=False,
    )
    assert p1.exists()

    with pytest.raises(FileExistsError):
        export_markdown_to_obsidian(
            vault_path=str(vault),
            filename="MSFT_Brief.md",
            markdown_content="# Overwrite Attempt",
            subfolder="10-企业研究",
            overwrite=False,
        )

    p2 = export_markdown_to_obsidian(
        vault_path=str(vault),
        filename="MSFT_Brief.md",
        markdown_content="# Explicit Confirmed Update",
        subfolder="10-企业研究",
        overwrite=True,
    )
    assert "Explicit Confirmed Update" in p2.read_text(encoding="utf-8")


def test_gemini_local_key_store_masks_secret_in_public_status(tmp_path: Path) -> None:
    cfg = Settings(DATA_ROOT=str(tmp_path / "data"), GEMINI_API_KEY="")
    raw_secret = "AIzaSySecretExampleKey123456789"
    public_after_save = save_local_ai_config(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key=raw_secret,
        settings=cfg,
    )
    assert public_after_save["configured"] is True
    assert public_after_save["provider"] == "gemini"
    assert public_after_save["masked_key"] == mask_api_key(raw_secret)
    assert raw_secret not in str(public_after_save)
    assert raw_secret not in str(get_public_ai_status(cfg))

