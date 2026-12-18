"""Keyword-weighted FAQ search with strict relevance gating and audience filtering."""

from __future__ import annotations

import math
import re
from typing import Any

from app.auth import ToolError, can_view_internal_faqs
from app.store import store

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "am",
        "was",
        "were",
        "be",
        "been",
        "being",
        "to",
        "of",
        "in",
        "for",
        "on",
        "with",
        "at",
        "by",
        "from",
        "as",
        "do",
        "does",
        "did",
        "can",
        "could",
        "would",
        "should",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "i",
        "me",
        "my",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "it",
        "its",
        "they",
        "their",
        "them",
        "this",
        "that",
        "these",
        "those",
        "what",
        "when",
        "where",
        "who",
        "whom",
        "whose",
        "which",
        "how",
        "why",
        "there",
        "here",
        "if",
        "or",
        "and",
        "but",
        "not",
        "no",
        "yes",
        "about",
        "into",
        "get",
        "gets",
        "got",
        "any",
        "some",
        "all",
        "have",
        "has",
        "had",
        "much",
        "many",
    }
)


def _normalize_token(token: str) -> str:
    """Apply lightweight deterministic stemming for English query/FAQ matching."""
    w = token.lower()
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith(("ches", "shes", "sses", "xes", "zes")) and len(w) > 5:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]

    if w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]

    if w.endswith("e") and len(w) > 4 and w not in ("date", "time", "note", "home", "life"):
        w = w[:-1]
    return w


def tokenize(text: str) -> list[str]:
    """Tokenize and normalize non-stopword alphanumeric terms."""
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    for tok in raw_tokens:
        if tok in _STOPWORDS:
            continue
        norm = _normalize_token(tok)
        if norm in _STOPWORDS:
            continue
        out.append(norm)
    return out


def _build_idf(faqs: list[dict[str, Any]]) -> tuple[dict[str, float], float]:
    n = len(faqs)
    df: dict[str, int] = {}
    for faq in faqs:
        doc_tokens = set(tokenize(faq["question"]) + tokenize(faq["answer"]) + tokenize(faq["category"]))
        for tok in doc_tokens:
            df[tok] = df.get(tok, 0) + 1
    idf = {tok: math.log((n + 1) / (freq + 1)) + 1.0 for tok, freq in df.items()}
    unseen_idf = math.log((n + 1) / 1.0) + 1.0
    return idf, unseen_idf


def search_faqs(role: str, query: str) -> list[dict[str, Any]]:
    """Search deduplicated FAQs visible to role; return top <=3 or raise not_found."""
    q_tokens_list = tokenize(query)
    # Deduplicate preserving order
    q_tokens = list(dict.fromkeys(q_tokens_list))
    if not q_tokens:
        raise ToolError(
            "not_found",
            "No relevant FAQ found for that query. Try including specific program keywords (e.g. session, reschedule, refund, winter break).",
        )

    all_faqs = store.faqs
    idf, unseen_idf = _build_idf(all_faqs)
    total_q_idf = sum(idf.get(tok, unseen_idf) for tok in q_tokens)

    allow_internal = can_view_internal_faqs(role)
    visible_faqs = [f for f in all_faqs if allow_internal or f["audience"] == "all"]

    scored: list[tuple[float, dict[str, Any]]] = []
    norm_query_phrase = " ".join(q_tokens)

    for faq in visible_faqs:
        q_set = set(tokenize(faq["question"]))
        a_set = set(tokenize(faq["answer"]))
        c_set = set(tokenize(faq["category"]))
        all_doc_set = q_set | a_set | c_set

        matched_tokens = [tok for tok in q_tokens if tok in all_doc_set]
        if not matched_tokens:
            continue

        matched_idf = sum(idf.get(tok, unseen_idf) for tok in matched_tokens)
        idf_ratio = matched_idf / total_q_idf if total_q_idf > 0 else 0.0
        coverage = len(matched_tokens) / len(q_tokens)

        # Relevance gate: avoid returning weak / nearest-guess matches.
        if len(q_tokens) == 1:
            tok = q_tokens[0]
            if tok not in q_set and idf.get(tok, 0.0) < 2.2:
                continue
        else:
            if idf_ratio < 0.5 or coverage < 0.5:
                continue
            if len(matched_tokens) == 1 and not any(tok in q_set for tok in matched_tokens):
                continue

        score = 0.0
        for tok in matched_tokens:
            w = idf.get(tok, unseen_idf)
            field_weight = (
                (3.0 if tok in q_set else 0.0)
                + (1.2 if tok in a_set else 0.0)
                + (0.6 if tok in c_set else 0.0)
            )
            score += w * field_weight

        # Boost by query coverage and exact question phrase overlap
        score *= 0.5 + coverage
        q_norm_str = " ".join(tokenize(faq["question"]))
        if norm_query_phrase and norm_query_phrase in q_norm_str:
            score += 4.0

        scored.append((score, faq))

    if not scored:
        raise ToolError(
            "not_found",
            "No relevant FAQ found for that query.",
        )

    scored.sort(key=lambda pair: (-pair[0], pair[1]["faq_id"]))
    top = [
        {
            "faq_id": faq["faq_id"],
            "question": faq["question"],
            "answer": faq["answer"],
            "updated_at": faq["updated_at"],
        }
        for _, faq in scored[:3]
    ]
    return top
