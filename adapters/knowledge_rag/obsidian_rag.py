from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any


def probe_obsidian_and_rag(vault_path: str, knowledge_python_exe: str) -> dict[str, Any]:
    vault = Path(vault_path)
    lancedb_dir = vault / ".lancedb"
    search_script = vault / "scripts" / "search_kb.py"
    py_exe = Path(knowledge_python_exe)

    ready = vault.exists() and search_script.exists() and py_exe.exists()
    return {
        "status": "AVAILABLE" if ready else ("INSTALLED_NOT_VERIFIED" if vault.exists() else "NOT_INSTALLED"),
        "vault_path": vault_path,
        "vault_exists": vault.exists(),
        "lancedb_exists": lancedb_dir.exists(),
        "rag_script_exists": search_script.exists(),
        "knowledge_python_exists": py_exe.exists(),
        "notes": (
            f"Obsidian vault ('{vault_path}') + LanceDB/Okapi-BM25 hybrid RAG ('{search_script.name}') verified."
            if ready
            else "Obsidian vault or RAG search script partially configured; local Markdown fallback active."
        ),
    }


def search_obsidian_knowledge_base(
    query: str,
    vault_path: str,
    knowledge_python_exe: str,
    top_k: int = 5,
) -> dict[str, Any]:
    """
    Strictly read-only knowledge base retrieval.
    1) Invokes existing `D:/Economics-Finance/scripts/search_kb.py` in `knowledge-os` env
       (which automatically falls back to local Okapi BM25 when Ollama is offline).
    2) Falls back to scanning `10-企业研究` & `07-量化金融` Markdown files if subprocess unavailable.
    Note: RAG is strictly for unstructured notes/textbooks, never a substitute for SQL numerical queries.
    """
    vault = Path(vault_path)
    search_script = vault / "scripts" / "search_kb.py"
    py_exe = Path(knowledge_python_exe)

    if vault.exists() and search_script.exists() and py_exe.exists():
        try:
            proc = subprocess.run(
                [
                    str(py_exe),
                    str(search_script),
                    "--query",
                    query,
                    "--collection",
                    "all",
                    "--top-k",
                    str(max(1, min(10, top_k))),
                ],
                cwd=str(vault),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw = proc.stdout.strip()
                snippets = [blk.strip() for blk in raw.split("\n\n") if blk.strip()][:top_k]
                return {
                    "engine": "knowledge-os-lancedb-bm25",
                    "query": query,
                    "results": [{"snippet": s[:900], "source": str(vault)} for s in snippets],
                }
        except Exception:
            pass

    # Pure local read-only Markdown keyword scan fallback
    hits: list[dict[str, str]] = []
    if vault.exists():
        terms = [t.lower() for t in re.split(r"\s+", query.strip()) if len(t) >= 2]
        for folder_name in ("10-企业研究", "07-量化金融", "06-投资学", "05-会计与财务分析"):
            sub = vault / folder_name
            if not sub.exists():
                continue
            for md_file in list(sub.rglob("*.md"))[:80]:
                try:
                    txt = md_file.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                low = txt.lower()
                if any(term in low for term in terms):
                    hits.append(
                        {
                            "source": str(md_file),
                            "snippet": txt[:600].strip(),
                        }
                    )
                    if len(hits) >= top_k:
                        break
            if len(hits) >= top_k:
                break

    return {
        "engine": "obsidian-markdown-fallback",
        "query": query,
        "results": hits,
    }


def export_markdown_to_obsidian(
    vault_path: str,
    filename: str,
    markdown_content: str,
    subfolder: str = "10-企业研究/AQUILA-Reports",
    overwrite: bool = False,
) -> Path:
    """
    Exports an approved research report to Obsidian Vault.
    CRITICAL RULE: Never overwrites an existing note unless `overwrite=True` is explicitly confirmed by the user.
    """
    vault = Path(vault_path)
    if not vault.exists():
        raise FileNotFoundError(f"Obsidian vault path '{vault_path}' does not exist.")

    safe_name = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", filename).strip("_")
    if not safe_name.endswith(".md"):
        safe_name += ".md"

    target_dir = vault / subfolder
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / safe_name

    if target_file.exists() and not overwrite:
        raise FileExistsError(
            f"Note '{target_file}' already exists. Overwrite is disabled unless overwrite=True is explicitly confirmed."
        )

    target_file.write_text(markdown_content, encoding="utf-8")
    return target_file
