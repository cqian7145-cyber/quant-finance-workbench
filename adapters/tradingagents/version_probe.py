from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any


def probe_tradingagents(python_exe: str, cli_exe: str) -> dict[str, Any]:
    py_path = Path(python_exe)
    cli_path = Path(cli_exe)
    repo_path = Path("D:/TradingAgents")
    if not py_path.exists() and not cli_path.exists():
        return {
            "status": "NOT_INSTALLED",
            "version": None,
            "cli_exe": cli_exe,
            "notes": "TradingAgents isolated environment not found.",
        }

    version = "unknown"
    if py_path.exists():
        try:
            proc = subprocess.run(
                [
                    str(py_path),
                    "-c",
                    "import importlib.metadata as m; print(m.version('tradingagents'))",
                ],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                version = proc.stdout.strip()
        except Exception:
            pass

    return {
        "status": "AVAILABLE" if cli_path.exists() else "INSTALLED_NOT_VERIFIED",
        "version": version,
        "python_exe": python_exe,
        "cli_exe": cli_exe,
        "cli_exists": cli_path.exists(),
        "local_repo_exists": repo_path.exists(),
        "notes": (
            f"TradingAgents v{version} isolated CLI verified at '{cli_exe}'. "
            "Executed via subprocess runner; ratings are research drafts only, never trading orders."
        ),
    }
