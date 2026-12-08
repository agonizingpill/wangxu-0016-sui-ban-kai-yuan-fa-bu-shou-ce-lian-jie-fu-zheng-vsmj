"""Rank short, multilingual migration passages with character-level TF-IDF.

The shortlist is a list of *content seats*, not raw sections.  The same
migration body published on the 2.4 line and on a copy line at different paths
(or arriving again in a later revision) has one ``passage_sha256`` and therefore
occupies exactly one seat.  Every matching path/version is retained on the seat
as an occurrence so the full trail stays queryable.  A body that was edited,
or whose migration steps differ, gets a different content digest and is a
different seat -- grouping is exact identity, never fuzzy clustering.

Seat identities are derived from the content digest, so recomputing a batch
(ranking retry, checklist rebuild) yields the same seats in the same order and
never adds seats.
"""
from hashlib import sha256

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

SEAT_LIMIT = 6


def body_digest(passage: str) -> str:
    """Canonical digest of the parsed passage body (CRLF/leading-tail trimmed)."""
    canonical = passage.replace("\r\n", "\n").replace("\r", "\n").strip()
    return sha256(canonical.encode("utf-8")).hexdigest()


def content_key(section: dict) -> str:
    """Stable identity of the section's 正文: the stored passage digest when present."""
    digest = section.get("passage_sha256")
    if isinstance(digest, str) and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
        return digest
    return body_digest(section["passage"])


def _document(section: dict) -> str:
    # Heading is part of the similarity text (as in the original ranker) but NOT
    # part of the content identity: copies may carry a different title/fragment.
    return section["heading"] + "\n" + section["passage"]


def build_index(sections: list[dict]):
    """Fit one character n-gram TF-IDF index over a whole corpus."""
    indexer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
    matrix = indexer.fit_transform([_document(section) for section in sections])
    return indexer, matrix


def score_contexts(indexer, matrix, contexts: list[str]):
    """Cosine similarity matrix with shape ``(len(contexts), len(sections))``."""
    if not contexts:
        return np.zeros((0, matrix.shape[0]), dtype=float)
    return cosine_similarity(indexer.transform(list(contexts)), matrix)


def _occurrence(section: dict, score: float) -> dict:
    return {
        "section_id": section.get("id"),
        "branch": section.get("branch"),
        "locale": section.get("locale"),
        "path": section["path"],
        "fragment": section["fragment"],
        "heading": section["heading"],
        "line_number": section.get("line_number"),
        "source_revision": section.get("source_revision"),
        "document_sha256": section.get("document_sha256"),
        "passage_sha256": content_key(section),
        "is_current": bool(section["is_current"]) if "is_current" in section else True,
        "attested": bool(section.get("checked_by")),
        "export_ref": section.get("export_ref"),
        "confirmed_line": section.get("confirmed_line"),
        "score": round(float(score), 7),
    }


def _coordinate_key(row: dict) -> tuple:
    return (
        row.get("path") or "",
        row.get("fragment") or "",
        row.get("source_revision") or "",
        row.get("section_id") if row.get("section_id") is not None else 0,
    )


def _build_seat(key: str, members: list[tuple[dict, float]]) -> dict:
    occurrences = [_occurrence(section, score) for section, score in members]
    # The actionable primary landing is the best-scoring occurrence; equal
    # scores resolve by path/anchor/revision/id so the choice is retry-stable.
    primary = min(occurrences, key=lambda row: (-row["score"], _coordinate_key(row)))
    coordinate_sorted = sorted(occurrences, key=_coordinate_key)
    return {
        "seat_id": f"seat-{key[:16]}",
        "content_sha256": key,
        # Top-level keys mirror the historical candidate shape and describe
        # the primary (default) landing occurrence.
        "section_id": primary["section_id"],
        "path": primary["path"],
        "fragment": primary["fragment"],
        "heading": primary["heading"],
        "score": primary["score"],
        "source_revision": primary["source_revision"],
        "passage_sha256": key,
        "document_sha256": primary["document_sha256"],
        "attested": primary["attested"],
        "occurrence_count": len(occurrences),
        "path_count": len({row["path"] for row in occurrences}),
        "revision_count": len({row["source_revision"] for row in occurrences if row["source_revision"]}),
        "occurrences": coordinate_sorted,
    }


def rank_seats(context: str, sections: list[dict], *, limit: int = SEAT_LIMIT,
               similarities=None) -> list[dict]:
    """Rank up to ``limit`` distinct content seats for one retired-link context."""
    if not sections:
        return []
    if similarities is None:
        indexer, matrix = build_index(sections)
        similarities = score_contexts(indexer, matrix, [context])[0]

    groups: dict[str, list[tuple[dict, float]]] = {}
    for section, similarity in zip(sections, similarities, strict=True):
        score = float(similarity)
        if score <= 0:
            continue
        groups.setdefault(content_key(section), []).append((section, score))

    seats = [_build_seat(key, members) for key, members in groups.items()]
    seats.sort(key=lambda seat: (-seat["score"], seat["path"] or "", seat["fragment"] or "",
                                 seat["content_sha256"]))
    return seats[:limit]


def match(context, sections, *, limit=SEAT_LIMIT) -> list[dict]:
    """Backwards-compatible entry point: one candidate row per content seat."""
    return rank_seats(context, sections, limit=limit)


def rank_many(contexts: list[str], sections: list[dict], *, limit: int = SEAT_LIMIT) -> list[list[dict]]:
    """Score many link contexts against a single shared corpus index.

    Fitting the TF-IDF index once is what makes a whole 600-section book with
    160 retired links finish the checklist well inside the 60-second budget.
    """
    if not contexts:
        return []
    if not sections:
        return [[] for _ in contexts]
    indexer, matrix = build_index(sections)
    scores = score_contexts(indexer, matrix, contexts)
    return [
        rank_seats(context, sections, limit=limit, similarities=scores[index])
        for index, context in enumerate(contexts)
    ]
