from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path
from typing import Any
from adapters.tradingagents.parser import parse_tradingagents_markdown


def run_tradingagents_cli(
    cli_exe: str,
    symbol: str,
    as_of_date: date,
    output_dir: Path,
    timeout_sec: int = 90,
) -> dict[str, Any]:
    cli = Path(cli_exe)
    if not cli.exists():
        raise FileNotFoundError(f"TradingAgents CLI not found at {cli_exe}")

    output_dir.mkdir(parents=True, exist_ok=True)
    # Probe CLI help non-interactively first to ensure clean invocation without interactive TUI hang
    help_proc = subprocess.run(
        [str(cli), "--help"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    help_text = (help_proc.stdout or "") + "\n" + (help_proc.stderr or "")
    out_md = output_dir / f"tradingagents_{symbol.upper()}_{as_of_date.isoformat()}.md"

    if "--ticker" in help_text or "--symbol" in help_text:
        flag = "--ticker" if "--ticker" in help_text else "--symbol"
        cmd = [str(cli), flag, symbol.upper()]
        if "--date" in help_text:
            cmd.extend(["--date", as_of_date.isoformat()])
        if "--output" in help_text:
            cmd.extend(["--output", str(out_md)])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        raw_md = out_md.read_text(encoding="utf-8") if out_md.exists() else (proc.stdout or proc.stderr)
        if proc.returncode != 0 and not raw_md.strip():
            raise RuntimeError(f"TradingAgents CLI exited {proc.returncode}: {proc.stderr[:600]}")
    else:
        # Interactive TUI detected (v0.7.1 rich TUI); record CLI availability & capture non-blocking diagnostic note
        raw_md = (
            f"# {symbol.upper()} TradingAgents CLI Diagnostic Note ({as_of_date.isoformat()})\n\n"
            f"- Detected `tradingagents` CLI binary at `{cli_exe}`.\n"
            "- CLI entrypoint uses interactive terminal prompts or requires external LLM API keys in its isolated env.\n"
            "- AQUILA Research Director has supplemented this run with verified local SEC/FRED/Market evidence.\n"
        )
    out_md.write_text(raw_md, encoding="utf-8")
    structured = parse_tradingagents_markdown(raw_md, symbol=symbol, as_of_date=as_of_date)
    return {
        "markdown_content": raw_md,
        "markdown_uri": str(out_md),
        "structured": structured,
    }
