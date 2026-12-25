"""Retrieval part of the RAG: splits knowledge files, scripts and notebooks into chunks and searches them with BM25.

BM25 is a keyword search (no API, no GPU). The assistant writes its search queries in English,
because the code and knowledge files are in English.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from . import config

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u0600-\u06FF]+")


def _tokens(text: str) -> list[str]:
    toks = []
    for t in TOKEN_RE.findall(text.lower()):
        toks.append(t)
        if "_" in t:                         # vel_last_120d_mm_yr -> also vel, last, 120d ...
            toks.extend(p for p in t.split("_") if p)
    return toks


def _chunk_markdown(text: str, source: str) -> list[dict]:
    parts = re.split(r"(?m)^(?=#{1,3} )", text)
    out = []
    for p in parts:
        p = p.strip()
        if len(p) < 30:
            continue
        title = p.splitlines()[0].lstrip("# ").strip()
        out.append({"source": source, "section": title, "text": p})
    return out


def _chunk_python(text: str, source: str, max_lines: int = 70) -> list[dict]:
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if re.match(r"^(def |class |    def |# =+)", l)] or [0]
    if starts[0] != 0:
        starts = [0] + starts
    starts.append(len(lines))
    out = []
    for a, b in zip(starts[:-1], starts[1:]):
        for s in range(a, b, max_lines):
            block = "\n".join(lines[s:min(b, s + max_lines)]).strip()
            if len(block) > 40:
                head = block.splitlines()[0][:80]
                out.append({"source": source, "section": f"lines {s + 1}-{min(b, s + max_lines)}: {head}", "text": block})
    return out


def _chunk_notebook(path: Path, source: str) -> list[dict]:
    try:
        nb = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for i, cell in enumerate(nb.get("cells", [])):
        src = "".join(cell.get("source", "")).strip()
        if len(src) < 40:
            continue
        kind = cell.get("cell_type", "code")
        out.append({"source": source, "section": f"cell {i} ({kind})", "text": src[:4000]})
    return out


@lru_cache(maxsize=1)
def build_index():
    chunks = []
    for md in sorted(config.KNOWLEDGE_DIR.glob("*.md")):
        chunks += _chunk_markdown(md.read_text(encoding="utf-8"), f"knowledge/{md.name}")
    from . import tools                                      # numbers of the data in use, written fresh every time
    chunks += _chunk_markdown(tools.snapshot_markdown(), "knowledge/00_current_snapshot (from the live data)")

    def files(sources):
        for root, pattern, label in sources:
            for p in sorted(root.glob(pattern)):
                rel = str(p.relative_to(root)).replace("\\", "/")
                yield p, f"{label}/{rel}" if label else rel

    for p, name in files(config.TEXT_SOURCES):
        chunks += _chunk_markdown(p.read_text(encoding="utf-8", errors="ignore"), name)
    for p, name in files(config.CODE_SOURCES):
        chunks += _chunk_python(p.read_text(encoding="utf-8", errors="ignore"), name)
    for p, name in files(config.NOTEBOOK_SOURCES):
        chunks += _chunk_notebook(p, name)
    bm25 = BM25Okapi([_tokens(c["section"] + " " + c["text"]) for c in chunks])
    return chunks, bm25


def search(query: str, top_k: int = 5) -> list[dict]:
    chunks, bm25 = build_index()
    scores = bm25.get_scores(_tokens(query))
    # small boost for the curated knowledge files
    ranked = sorted(range(len(chunks)),
                    key=lambda i: scores[i] * (1.3 if chunks[i]["source"].startswith("knowledge/") else 1.0),
                    reverse=True)
    out = []
    for i in ranked[:top_k]:
        if scores[i] <= 0:
            break
        c = chunks[i]
        out.append({"source": c["source"], "section": c["section"], "text": c["text"][:2500],
                    "score": round(float(scores[i]), 2)})
    return out


def index_stats() -> dict:
    chunks, _ = build_index()
    by = {}
    for c in chunks:
        key = c["source"].split("/")[0]
        by[key] = by.get(key, 0) + 1
    return {"chunks": len(chunks), "by_folder": by}
