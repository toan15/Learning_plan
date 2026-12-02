from __future__ import annotations

import re
import unicodedata
from typing import Sequence


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "D")


def _tokenize(text: str) -> list[str]:
    lowered = text.lower()
    exact_tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ_]{2,}", lowered)
    ascii_tokens = re.findall(r"[0-9a-zA-Z_]{2,}", _strip_accents(lowered))
    return list(dict.fromkeys([*exact_tokens, *ascii_tokens]))


def retrieve_relevant_segments(
    query: str,
    segments: Sequence,
    exclude_codes: set[str] | None = None,
    top_k: int = 5,
) -> list:
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    exclude = exclude_codes or set()
    scored: list[tuple[float, object]] = []

    for seg in segments:
        if seg.segment_code in exclude:
            continue
        haystack = f"{seg.heading} {seg.content}".lower()
        haystack_ascii = _strip_accents(haystack)

        score = 0.0
        for tok in query_tokens:
            if tok in haystack:
                score += 2.0
            elif tok in haystack_ascii:
                score += 1.2
        if score > 0:
            scored.append((score, seg))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [seg for _, seg in scored[:top_k]]
