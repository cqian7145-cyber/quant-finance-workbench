from __future__ import annotations

from datetime import date, datetime, time as dtime, timezone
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


def _note_is_visible_as_of(md_file: Path, text: str, as_of_date: date | None) -> bool:
    """
    Enforces Point-in-Time cutoff on local Obsidian notes so historical back-evaluations
    (`as_of_date < today`) never leak future research notes written after `as_of_date`!
    Checks YAML frontmatter (`as_of_date`, `date`, `created`) first, falling back to file mtime.
    """
    if as_of_date is None or as_of_date >= datetime.now(timezone.utc).date():
        return True

    if text.startswith("---"):
        end_idx = text.find("---", 3)
        if end_idx != -1:
            fm = text[3:end_idx]
            for key in ("as_of_date", "date", "created", "updated"):
                m = re.search(rf"^{key}\s*:\s*['\"]?(\d{{4}}-\d{{2}}-\d{{2}})", fm, flags=re.MULTILINE)
                if m:
                    try:
                        note_dt = date.fromisoformat(m.group(1))
                        return note_dt <= as_of_date
                    except ValueError:
                        pass

    cutoff_ts = datetime.combine(as_of_date, dtime(23, 59, 59), tzinfo=timezone.utc).timestamp()
    try:
        return md_file.stat().st_mtime <= cutoff_ts
    except OSError:
        return False


def search_obsidian_knowledge_base(
    query: str,
    vault_path: str,
    knowledge_python_exe: str,
    top_k: int = 5,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """
    Strictly read-only knowledge base retrieval with Point-in-Time (`as_of_date`) filtering.
    1) When querying current/live state (`as_of_date` is None or today), invokes existing
       `D:/Economics-Finance/scripts/search_kb.py` in `knowledge-os` env.
    2) For historical PIT cutoffs (`as_of_date < today`) or when subprocess is unavailable,
       uses the PIT-guarded local Okapi-BM25 / keyword Markdown scanner so future notes cannot leak.
    """
    vault = Path(vault_path)
    search_script = vault / "scripts" / "search_kb.py"
    py_exe = Path(knowledge_python_exe)
    is_historical_pit = as_of_date is not None and as_of_date < datetime.now(timezone.utc).date()

    if not is_historical_pit and vault.exists() and search_script.exists() and py_exe.exists():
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
                    "as_of_date": as_of_date.isoformat() if as_of_date else None,
                    "results": [{"snippet": s[:900], "source": str(vault)} for s in snippets],
                }
        except Exception:
            pass

    # PIT-enforced local read-only Markdown scanner
    scored_hits: list[tuple[int, dict[str, str]]] = []
    if vault.exists():
        terms = [t.lower() for t in re.split(r"\s+", query.strip()) if len(t) >= 2]
        for folder_name in ("10-企业研究", "07-量化金融", "06-投资学", "05-会计与财务分析"):
            sub = vault / folder_name
            if not sub.exists():
                continue
            for md_file in list(sub.rglob("*.md"))[:120]:
                try:
                    txt = md_file.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                if not _note_is_visible_as_of(md_file, txt, as_of_date):
                    continue
                low = txt.lower()
                matched_count = sum(1 for term in terms if term in low) if terms else 1
                if matched_count > 0:
                    scored_hits.append(
                        (
                            matched_count,
                            {
                                "source": str(md_file),
                                "snippet": txt[:650].strip(),
                            },
                        )
                    )

    scored_hits.sort(key=lambda x: x[0], reverse=True)
    hits = [item for _, item in scored_hits[:top_k]]
    return {
        "engine": "obsidian-pit-markdown-scanner" if is_historical_pit else "obsidian-markdown-fallback",
        "query": query,
        "as_of_date": as_of_date.isoformat() if as_of_date else None,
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
    CRITICAL SECURITY & SAFETY RULES:
    1) Canonicalizes `vault` and `target_file` via `.resolve()` and enforces `is_relative_to(resolved_vault)`
       to block `../`, absolute drive paths, and symlink path-traversal attacks!
    2) Never overwrites an existing note unless `overwrite=True` is explicitly confirmed by the user.
    """
    vault = Path(vault_path)
    if not vault.exists():
        raise FileNotFoundError(f"Obsidian vault path '{vault_path}' does not exist.")
    resolved_vault = vault.resolve()

    clean_sub = (subfolder or "10-企业研究/AQUILA-Reports").strip().replace("\\", "/")
    if (
        clean_sub.startswith("/")
        or ":" in clean_sub
        or any(seg in ("..", ".") for seg in clean_sub.split("/") if seg)
    ):
        raise PermissionError(
            f"Path traversal blocked: subfolder '{subfolder}' must be a safe relative path inside the Obsidian vault."
        )

    raw_base = Path(filename).name
    safe_name = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", raw_base).strip("._")
    if not safe_name:
        safe_name = "AQUILA_Report.md"
    if not safe_name.endswith(".md"):
        safe_name += ".md"

    target_dir = (resolved_vault / clean_sub).resolve()
    if not target_dir.is_relative_to(resolved_vault):
        raise PermissionError(
            f"Path traversal blocked: resolved directory '{target_dir}' escapes Obsidian vault '{resolved_vault}'."
        )

    target_file = (target_dir / safe_name).resolve()
    if not target_file.is_relative_to(resolved_vault) or target_file == resolved_vault:
        raise PermissionError(
            f"Path traversal blocked: resolved file '{target_file}' escapes Obsidian vault '{resolved_vault}'."
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    if target_file.exists() and not overwrite:
        raise FileExistsError(
            f"Note '{target_file}' already exists. Overwrite is disabled unless overwrite=True is explicitly confirmed."
        )

    target_file.write_text(markdown_content, encoding="utf-8")
    return target_file
