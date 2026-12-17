from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from typing import Any
import httpx


def _resolve_httpx_proxy(explicit_proxy: str | None = None) -> str | None:
    if explicit_proxy and explicit_proxy.strip():
        return explicit_proxy.strip()
    if os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY"):
        return None  # httpx reads env vars natively when trust_env=True
    sys_proxies = urllib.request.getproxies()
    proxy = sys_proxies.get("https") or sys_proxies.get("http")
    if proxy:
        if not proxy.startswith(("http://", "https://", "socks5://")):
            proxy = f"http://{proxy}"
        return proxy
    return None


SUPPORTED_GEMINI_MODELS: list[dict[str, str]] = [
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen — 日常任务推荐",
        "tier": "日常任务",
        "description": "日常代码生成、API 开发、Agent、项目分析、文档理解。",
    },
    {
        "id": "gemini-4-neon",
        "label": "Gemini 4 Neon — 困难任务 · 高速前沿推理",
        "tier": "困难任务",
        "description": "多文件重构、疑难 Bug、系统架构审查、复杂数学与金融研究。",
    },
    {
        "id": "gemini-4-carbon",
        "label": "Gemini 4 Carbon — 困难任务 · 旗舰深度推理",
        "tier": "困难任务",
        "description": "最强推理模型：多文件重构、疑难 Bug、系统架构审查、复杂数学与金融研究。",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite — 批量任务 · 低延迟低成本",
        "tier": "批量任务",
        "description": "适合高吞吐批量任务、快速初筛与轻量级 Copilot 问答。",
    },
    {
        "id": "gemini-2.5-flash",
        "label": "Gemini 2.5 Flash (Legacy · Fast Institutional Synthesis)",
        "tier": "兼容模型",
        "description": "上一代快速通用合成模型。",
    },
    {
        "id": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro (Legacy · Deep Multi-Filing Reasoning)",
        "tier": "兼容模型",
        "description": "上一代深度推理模型。",
    },
    {
        "id": "gemini-2.5-flash-lite",
        "label": "Gemini 2.5 Flash-Lite (Legacy · Ultra-Low Latency)",
        "tier": "兼容模型",
        "description": "上一代超低延迟轻量模型。",
    },
    {
        "id": "gemini-2.0-flash",
        "label": "Gemini 2.0 Flash (Legacy · General Purpose)",
        "tier": "兼容模型",
        "description": "旧版通用模型。",
    },
]

RESEARCH_SYSTEM_INSTRUCTION = """You are AQUILA Research Director, an institutional US equity fundamental and quantitative research analyst.
STRICT SAFETY & EVIDENCE RULES:
1. Ground every numerical figure strictly in the provided VERIFIED_FACTS and VERIFIED_CALCULATIONS. Never invent or hallucinate unverified financial numbers.
2. Reference claim IDs inline (e.g. [CLAIM-XBRL-01], [CLAIM-MACRO-01], [CLAIM-CALC-PRICE-01]) when citing figures.
3. Explicitly separate facts, calculations, hypotheses, bull_case, bear_case, risks, and unknowns.
4. AQUILA is a research and educational workstation, NOT a broker or investment advisor. Never output live buy/sell order commands or personalized investment advice.
5. Respond in the same language as the user's Research Question (Chinese if the question contains Chinese, otherwise English).
6. Return ONLY a valid JSON object matching keys: "summary" (string), "hypotheses" (array of strings), "bull_case" (array of strings), "bear_case" (array of strings), "risks" (array of strings), "unknowns" (array of strings)."""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
    raise ValueError("Model response did not contain a valid JSON object.")


class GeminiAdapter:
    """
    Native Google Gemini REST v1beta adapter (`models/{model}:generateContent`).
    Passes API key exclusively via `x-goog-api-key` HTTP header so secrets never appear in URLs or logs.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-4-hydrogen",
        api_base: str = "https://generativelanguage.googleapis.com/v1beta",
        proxy_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-4-hydrogen"
        self.api_base = api_base.rstrip("/")
        self.proxy = _resolve_httpx_proxy(proxy_url)
        self.timeout = timeout

    def _is_gemini_4(self) -> bool:
        m = self.model.removeprefix("models/").lower()
        return m.startswith("gemini-4-")

    def _endpoint(self, model_override: str | None = None) -> str:
        m = (model_override or self.model).strip()
        if m.startswith("models/"):
            m = m.removeprefix("models/")
        return f"{self.api_base}/models/{m}:generateContent"

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    @staticmethod
    def _extract_candidate_text(payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini API returned zero candidates (check prompt safety or model quota).")
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        texts = [str(p.get("text", "")) for p in parts if "text" in p and not p.get("thought")]
        joined = "\n".join(texts).strip()
        if not joined:
            raise RuntimeError("Gemini API returned empty text content.")
        return joined

    def test_connection(self) -> dict[str, Any]:
        if not self.api_key:
            raise ValueError("Gemini API Key is empty.")
        t0 = time.perf_counter()
        if self._is_gemini_4():
            gen_cfg: dict[str, Any] = {
                "maxOutputTokens": 512,
                "thinkingConfig": {"thinkingLevel": "low"},
            }
        else:
            gen_cfg = {
                "temperature": 0.0,
                "maxOutputTokens": 256,
            }
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": "Reply with the exact single word: READY"}],
                }
            ],
            "generationConfig": gen_cfg,
        }
        with httpx.Client(timeout=30.0, proxy=self.proxy) as client:
            resp = client.post(self._endpoint(), headers=self._headers(), json=body)
            if resp.status_code >= 400:
                err_detail = resp.text[:320]
                try:
                    err_detail = resp.json().get("error", {}).get("message", err_detail)
                except Exception:
                    pass
                raise RuntimeError(f"Gemini API HTTP {resp.status_code}: {err_detail}")
            data = resp.json()

        latency_ms = int((time.perf_counter() - t0) * 1000)
        reply = self._extract_candidate_text(data)
        return {
            "ok": True,
            "provider": "gemini",
            "model": self.model,
            "latency_ms": latency_ms,
            "reply_excerpt": reply[:80],
        }

    def synthesize_research_brief(
        self,
        question: str,
        company_profile: dict[str, Any],
        facts_claims: list[dict[str, Any]],
        calc_claims: list[dict[str, Any]],
        rag_snippets: list[dict[str, Any]],
        as_of_date: str,
    ) -> dict[str, Any]:
        user_prompt = json.dumps(
            {
                "research_question": question,
                "pit_as_of_date": as_of_date,
                "company_profile": company_profile,
                "verified_facts": facts_claims,
                "verified_calculations": calc_claims,
                "local_knowledge_notes": rag_snippets[:3],
            },
            ensure_ascii=False,
            indent=2,
        )
        gen_cfg: dict[str, Any] = {
            "responseMimeType": "application/json",
        }
        if not self._is_gemini_4():
            gen_cfg["temperature"] = 0.15
        body = {
            "systemInstruction": {
                "parts": [{"text": RESEARCH_SYSTEM_INSTRUCTION}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_prompt}],
                }
            ],
            "generationConfig": gen_cfg,
        }
        with httpx.Client(timeout=self.timeout, proxy=self.proxy) as client:
            resp = client.post(self._endpoint(), headers=self._headers(), json=body)
            if resp.status_code >= 400:
                err_detail = resp.text[:320]
                try:
                    err_detail = resp.json().get("error", {}).get("message", err_detail)
                except Exception:
                    pass
                raise RuntimeError(f"Gemini synthesis HTTP {resp.status_code}: {err_detail}")
            raw_text = self._extract_candidate_text(resp.json())

        return _extract_json_object(raw_text)


class OpenAICompatibleAdapter:
    """OpenAI-compatible `/chat/completions` adapter (DeepSeek / OpenAI / Local Ollama)."""

    def __init__(
        self,
        api_key: str,
        api_base: str,
        model: str = "deepseek-chat",
        timeout: float = 35.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.api_base = api_base.rstrip("/")
        self.model = model.strip() or "deepseek-chat"
        self.timeout = timeout

    def test_connection(self) -> dict[str, Any]:
        if not self.api_base:
            raise ValueError("OpenAI-compatible API Base URL is required.")
        t0 = time.perf_counter()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{self.api_base}/chat/completions",
                headers=headers,
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": "Reply with READY"}],
                    "max_tokens": 16,
                    "temperature": 0.0,
                },
            )
            resp.raise_for_status()
            reply = resp.json()["choices"][0]["message"]["content"].strip()
        return {
            "ok": True,
            "provider": "openai_compatible",
            "model": self.model,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "reply_excerpt": reply[:80],
        }

    def synthesize_research_brief(
        self,
        question: str,
        company_profile: dict[str, Any],
        facts_claims: list[dict[str, Any]],
        calc_claims: list[dict[str, Any]],
        rag_snippets: list[dict[str, Any]],
        as_of_date: str,
    ) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        user_prompt = json.dumps(
            {
                "research_question": question,
                "pit_as_of_date": as_of_date,
                "company_profile": company_profile,
                "verified_facts": facts_claims,
                "verified_calculations": calc_claims,
                "local_knowledge_notes": rag_snippets[:3],
            },
            ensure_ascii=False,
        )
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.api_base}/chat/completions",
                headers=headers,
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": RESEARCH_SYSTEM_INSTRUCTION},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.15,
                },
            )
            resp.raise_for_status()
            raw_text = resp.json()["choices"][0]["message"]["content"].strip()
        return _extract_json_object(raw_text)
