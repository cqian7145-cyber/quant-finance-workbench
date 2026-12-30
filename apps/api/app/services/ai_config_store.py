from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adapters.llm.gemini_client import SUPPORTED_GEMINI_MODELS
from app.core.config import Settings, get_settings
from app.core.security import (
    protect_secret_dpapi,
    unprotect_secret_dpapi,
    validate_ai_api_base_safety,
)


@dataclass
class ResolvedAiConfig:
    provider: str  # "gemini" | "openai_compatible" | "local_deterministic"
    model: str
    api_key: str
    api_base: str
    key_source: str  # "local_vault" | "env" | "none"
    encrypted_at_rest: bool = False

    @property
    def is_llm_ready(self) -> bool:
        if self.provider == "gemini":
            return bool(self.api_key)
        if self.provider == "openai_compatible":
            return bool(self.api_base and self.api_key)
        return False


def mask_api_key(raw: str | None) -> str | None:
    if not raw:
        return None
    clean = raw.strip()
    if not clean:
        return None
    if len(clean) <= 8:
        return "••••••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def _vault_file(settings: Settings) -> Path:
    return settings.resolved_data_root / "ai_provider_config.json"


def _load_vault_dict(settings: Settings) -> dict[str, Any]:
    p = _vault_file(settings)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def resolve_ai_config(settings: Settings | None = None) -> ResolvedAiConfig:
    cfg = settings or get_settings()
    vault = _load_vault_dict(cfg)

    env_gemini_key = (cfg.gemini_api_key or cfg.google_api_key).strip()
    raw_vault_gemini = str(vault.get("gemini_api_key") or "").strip()
    raw_vault_openai = str(vault.get("openai_api_key") or "").strip()

    vault_gemini_key = unprotect_secret_dpapi(raw_vault_gemini).strip()
    vault_openai_key = unprotect_secret_dpapi(raw_vault_openai).strip()

    provider = str(vault.get("provider") or cfg.ai_provider or "gemini").strip().lower()
    if provider not in {"gemini", "openai_compatible", "local_deterministic"}:
        provider = "gemini"

    if provider == "gemini":
        key = vault_gemini_key or env_gemini_key
        key_source = "local_vault" if vault_gemini_key else ("env" if env_gemini_key else "none")
        model = str(vault.get("gemini_model") or cfg.gemini_model or "gemini-4-hydrogen").strip()
        base = str(vault.get("gemini_api_base") or cfg.gemini_api_base).strip()
        return ResolvedAiConfig(
            provider="gemini",
            model=model,
            api_key=key,
            api_base=base,
            key_source=key_source,
            encrypted_at_rest=raw_vault_gemini.startswith("dpapi:"),
        )

    if provider == "openai_compatible":
        key = vault_openai_key or cfg.ai_api_key.strip()
        key_source = "local_vault" if vault_openai_key else ("env" if cfg.ai_api_key.strip() else "none")
        model = str(vault.get("openai_model") or cfg.ai_model or "deepseek-chat").strip()
        base = str(vault.get("openai_api_base") or cfg.ai_api_base).strip()
        return ResolvedAiConfig(
            provider="openai_compatible",
            model=model,
            api_key=key,
            api_base=base,
            key_source=key_source,
            encrypted_at_rest=raw_vault_openai.startswith("dpapi:"),
        )

    return ResolvedAiConfig(
        provider="local_deterministic",
        model="evidence-synth-2.0",
        api_key="",
        api_base="",
        key_source="none",
        encrypted_at_rest=False,
    )


def get_public_ai_status(settings: Settings | None = None) -> dict[str, Any]:
    """Returns redacted AI engine status safe for frontend display (never exposes raw API keys)."""
    resolved = resolve_ai_config(settings)
    if resolved.provider == "gemini" and resolved.is_llm_ready:
        mode_label = f"Google Gemini ({resolved.model})"
    elif resolved.provider == "openai_compatible" and resolved.is_llm_ready:
        mode_label = f"OpenAI-Compatible ({resolved.model})"
    else:
        mode_label = "Local Evidence Engine (Set Gemini Key to Enable LLM)"

    return {
        "provider": resolved.provider,
        "model": resolved.model,
        "api_base": resolved.api_base if resolved.provider == "openai_compatible" else (resolved.api_base or "https://generativelanguage.googleapis.com/v1beta"),
        "configured": resolved.is_llm_ready,
        "masked_key": mask_api_key(resolved.api_key),
        "key_source": resolved.key_source,
        "encrypted_at_rest": resolved.encrypted_at_rest,
        "mode_label": mode_label,
        "supported_gemini_models": SUPPORTED_GEMINI_MODELS,
    }


def save_local_ai_config(
    provider: str,
    model: str | None = None,
    api_key: str | None = None,
    api_base: str | None = None,
    clear_key: bool = False,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Persists AI provider configuration into git-ignored `data/ai_provider_config.json`
    with Windows DPAPI encryption at rest (`dpapi:...`) and SSRF/exfiltration validation on `api_base`.
    """
    cfg = settings or get_settings()
    vault = _load_vault_dict(cfg)

    norm_provider = provider.strip().lower()
    if norm_provider not in {"gemini", "openai_compatible", "local_deterministic"}:
        raise ValueError(f"Unsupported AI provider '{provider}'.")

    providing_new_key = bool(api_key and api_key.strip() and "••••" not in api_key)

    vault["provider"] = norm_provider
    if norm_provider == "gemini":
        if model and model.strip():
            vault["gemini_model"] = model.strip()
        if api_base and api_base.strip():
            safe_base = validate_ai_api_base_safety(
                provider="gemini",
                requested_base=api_base,
                saved_base=str(vault.get("gemini_api_base") or cfg.gemini_api_base),
                using_saved_secret=(not providing_new_key and bool(vault.get("gemini_api_key"))),
            )
            vault["gemini_api_base"] = safe_base
        if clear_key:
            vault.pop("gemini_api_key", None)
        elif providing_new_key and api_key is not None:
            vault["gemini_api_key"] = protect_secret_dpapi(api_key.strip())
        elif "gemini_api_key" in vault and not str(vault["gemini_api_key"]).startswith("dpapi:"):
            # Automatically upgrade any legacy plaintext secret to DPAPI encrypted blob
            vault["gemini_api_key"] = protect_secret_dpapi(str(vault["gemini_api_key"]))
    elif norm_provider == "openai_compatible":
        if model and model.strip():
            vault["openai_model"] = model.strip()
        if api_base is not None and api_base.strip():
            safe_base = validate_ai_api_base_safety(
                provider="openai_compatible",
                requested_base=api_base,
                saved_base=str(vault.get("openai_api_base") or cfg.ai_api_base),
                using_saved_secret=(not providing_new_key and bool(vault.get("openai_api_key"))),
            )
            vault["openai_api_base"] = safe_base
        if clear_key:
            vault.pop("openai_api_key", None)
        elif providing_new_key and api_key is not None:
            vault["openai_api_key"] = protect_secret_dpapi(api_key.strip())
        elif "openai_api_key" in vault and not str(vault["openai_api_key"]).startswith("dpapi:"):
            vault["openai_api_key"] = protect_secret_dpapi(str(vault["openai_api_key"]))

    target = _vault_file(cfg)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(vault, indent=2), encoding="utf-8")
    return get_public_ai_status(cfg)
