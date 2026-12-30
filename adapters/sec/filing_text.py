from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import re
from typing import Any


class _SecHtmlTextStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "ix:header", "head"}:
            self._skip_depth += 1
        elif t in {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "ix:header", "head"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._chunks.append(data)

    def get_clean_text(self) -> str:
        raw = "".join(self._chunks)
        raw = raw.replace("\xa0", " ").replace("&#160;", " ")
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        non_empty = [ln for ln in lines if ln]
        return "\n".join(non_empty)


def strip_sec_html_to_text(html_content: str) -> str:
    parser = _SecHtmlTextStripper()
    parser.feed(html_content)
    return parser.get_clean_text()


def _slice_item_section(
    full_text: str,
    start_patterns: list[str],
    end_patterns: list[str],
    min_body_chars: int = 800,
    max_body_chars: int = 18000,
) -> str | None:
    """
    Finds the real body section (skipping short Table of Contents entries < `min_body_chars`).
    """
    best_body: str | None = None
    for sp in start_patterns:
        for m in re.finditer(sp, full_text, flags=re.IGNORECASE | re.MULTILINE):
            start_pos = m.start()
            tail = full_text[m.end(): m.end() + max_body_chars + 15000]
            end_offset = len(tail)
            for ep in end_patterns:
                em = re.search(ep, tail, flags=re.IGNORECASE | re.MULTILINE)
                if em and em.start() > 120:
                    end_offset = min(end_offset, em.start())
            candidate = full_text[start_pos: m.end() + end_offset].strip()
            if len(candidate) >= min_body_chars:
                best_body = candidate[:max_body_chars]
                # Prefer the longest substantive match rather than a TOC stub
                if len(best_body) >= 2200:
                    return best_body
    return best_body


def extract_10k_10q_narrative_sections(
    html_content: str,
    form_type: str,
    chunk_chars: int = 2400,
    max_chunks_per_section: int = 4,
) -> list[dict[str, Any]]:
    """
    Extracts Item 1A (Risk Factors) and Item 7 / Item 2 (MD&A) text chunks from official
    SEC 10-K / 10-Q HTML filings for Point-in-Time grounded qualitative AI synthesis.
    """
    text = strip_sec_html_to_text(html_content)
    if len(text) < 1000:
        return []

    form_upper = form_type.upper()
    specs: list[tuple[str, str, list[str], list[str]]] = []
    if "10-K" in form_upper:
        specs = [
            (
                "ITEM_1A_RISK",
                "Item 1A. Risk Factors",
                [r"^\s*ITEM\s+1A[\.\:\-\s]+RISK\s+FACTORS"],
                [r"^\s*ITEM\s+1B[\.\:\-\s]", r"^\s*ITEM\s+1C[\.\:\-\s]", r"^\s*ITEM\s+2[\.\:\-\s]+PROPERTIES"],
            ),
            (
                "ITEM_7_MDA",
                "Item 7. Management's Discussion and Analysis (MD&A)",
                [r"^\s*ITEM\s+7[\.\:\-\s]+MANAGEMENT['’]?S\s+DISCUSSION"],
                [r"^\s*ITEM\s+7A[\.\:\-\s]+QUANTITATIVE", r"^\s*ITEM\s+8[\.\:\-\s]+FINANCIAL\s+STATEMENTS"],
            ),
        ]
    elif "10-Q" in form_upper:
        specs = [
            (
                "ITEM_2_MDA",
                "Part I Item 2. Management's Discussion and Analysis (10-Q MD&A)",
                [r"^\s*ITEM\s+2[\.\:\-\s]+MANAGEMENT['’]?S\s+DISCUSSION"],
                [r"^\s*ITEM\s+3[\.\:\-\s]+QUANTITATIVE", r"^\s*ITEM\s+4[\.\:\-\s]+CONTROLS"],
            ),
            (
                "ITEM_1A_RISK",
                "Part II Item 1A. Risk Factors (10-Q)",
                [r"^\s*ITEM\s+1A[\.\:\-\s]+RISK\s+FACTORS"],
                [r"^\s*ITEM\s+2[\.\:\-\s]+UNREGISTERED", r"^\s*ITEM\s+6[\.\:\-\s]+EXHIBITS"],
            ),
        ]

    chunks_out: list[dict[str, Any]] = []
    for sec_code, sec_title, starts, ends in specs:
        body = _slice_item_section(text, starts, ends)
        if not body:
            continue
        paragraphs = [p.strip() for p in body.split("\n") if len(p.strip()) >= 40]
        cur_buf: list[str] = []
        cur_len = 0
        c_idx = 0
        for para in paragraphs:
            if cur_len + len(para) > chunk_chars and cur_buf:
                chunk_txt = "\n".join(cur_buf)
                chunks_out.append(
                    {
                        "section_code": sec_code,
                        "section_title": sec_title,
                        "chunk_index": c_idx,
                        "text_content": chunk_txt,
                        "content_hash": hashlib.sha256(chunk_txt.encode("utf-8")).hexdigest(),
                    }
                )
                c_idx += 1
                if c_idx >= max_chunks_per_section:
                    break
                cur_buf = [para]
                cur_len = len(para)
            else:
                cur_buf.append(para)
                cur_len += len(para)

        if cur_buf and c_idx < max_chunks_per_section:
            chunk_txt = "\n".join(cur_buf)
            chunks_out.append(
                {
                    "section_code": sec_code,
                    "section_title": sec_title,
                    "chunk_index": c_idx,
                    "text_content": chunk_txt,
                    "content_hash": hashlib.sha256(chunk_txt.encode("utf-8")).hexdigest(),
                }
            )

    return chunks_out
