"""Lightweight local NLP over text columns + optional Ollama quality summary."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import pandas as pd

from app.services.llm import LLMClient, LLMError

_TOKEN = re.compile(r"[A-Za-zÀ-ÿ]{3,}")
_POS = {
    "good",
    "great",
    "excellent",
    "normal",
    "stable",
    "improved",
    "ok",
    "clear",
    "valid",
    "bon",
    "bien",
    "normal",
    "stable",
    "amélioré",
}
_NEG = {
    "bad",
    "poor",
    "error",
    "fail",
    "failed",
    "critical",
    "abnormal",
    "missing",
    "invalid",
    "contaminated",
    "mauvais",
    "erreur",
    "échec",
    "critique",
    "anormal",
    "manquant",
    "invalide",
}


def preprocess_text(value: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(str(value or ""))]


def analyze_text_columns(frame: pd.DataFrame, max_cols: int = 5, max_rows: int = 5000) -> dict[str, Any]:
    text_cols = []
    for col in frame.columns:
        series = frame[col].astype(str)
        sample = series.head(200)
        avg_len = sample.str.len().mean() if len(sample) else 0
        numericish = pd.to_numeric(sample.str.replace(",", ".", regex=False), errors="coerce").notna().mean()
        if avg_len >= 8 and numericish < 0.5:
            text_cols.append(str(col))
        if len(text_cols) >= max_cols:
            break

    if not text_cols:
        return {"text_columns": [], "keywords": [], "sentiment": None, "text_stats": {}}

    subset = frame[text_cols].head(max_rows)
    tokens: list[str] = []
    pos = neg = neu = 0
    for col in text_cols:
        for value in subset[col].astype(str).tolist():
            words = preprocess_text(value)
            tokens.extend(words)
            score = sum(1 for w in words if w in _POS) - sum(1 for w in words if w in _NEG)
            if score > 0:
                pos += 1
            elif score < 0:
                neg += 1
            else:
                neu += 1

    keywords = [{"term": t, "count": c} for t, c in Counter(tokens).most_common(25)]
    total = max(1, pos + neg + neu)
    return {
        "text_columns": text_cols,
        "keywords": keywords,
        "sentiment": {
            "positive": pos,
            "negative": neg,
            "neutral": neu,
            "positive_pct": round(100.0 * pos / total, 2),
            "negative_pct": round(100.0 * neg / total, 2),
            "method": "lexicon",
        },
        "text_stats": {
            "documents_scanned": int(len(subset)),
            "token_count": len(tokens),
            "unique_tokens": len(set(tokens)),
        },
    }


async def summarize_quality(llm: LLMClient, results: dict[str, Any]) -> str:
    metrics = results.get("metrics") or {}
    anomalies = results.get("anomalies") or {}
    prompt = (
        "You are assisting laboratory staff. Summarise this DATA QUALITY report in 5-8 short bullet points. "
        "Do not invent numbers. Do not diagnose patients. Numbers are aggregates only.\n\n"
        f"rows={metrics.get('rows')}, columns={metrics.get('columns')}, "
        f"missing_cells={metrics.get('missing_cells')}, duplicate_rows={metrics.get('duplicate_rows')}, "
        f"quality_score={metrics.get('quality_score')}, anomaly_total={anomalies.get('total')}, "
        f"completeness={metrics.get('completeness')}, validity={metrics.get('validity')}, "
        f"uniqueness={metrics.get('uniqueness')}."
    )
    chunks: list[str] = []
    try:
        async for piece in llm.stream_chat(
            [
                {"role": "system", "content": "You write concise laboratory data-quality summaries."},
                {"role": "user", "content": prompt},
            ]
        ):
            if piece.text:
                chunks.append(piece.text)
    except LLMError as exc:
        return f"AI summary unavailable: {exc}"
    text = "".join(chunks).strip()
    return text or "AI summary produced no content."
