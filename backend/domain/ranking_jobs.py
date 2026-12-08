"""Shortlist contemporaneous passages for a named retired release link."""
from core.jobs import enqueue
from domain.guide_index import content_occurrences_for_keys, current_sections
from domain.passage_similarity import SEAT_LIMIT, match
from domain.release_register import lock_draft
from domain.retired_links import get_link, retired_targets


def request_ranking(conn, link_code):
    link = get_link(conn, link_code)
    lock_draft(conn, link["release_code"])
    return enqueue(conn, "rank_handbook_passages", {"link_code": link_code})


def attach_trace(conn, candidates):
    """Attach every stored path/version carrying each seat's exact body."""
    trace = content_occurrences_for_keys(conn, [seat["content_sha256"] for seat in candidates])
    for seat in candidates:
        seat["trace_occurrences"] = trace.get(seat["content_sha256"], [])
    return candidates


def rank(conn, link_code, *, limit=SEAT_LIMIT):
    link = get_link(conn, link_code)
    release, _ = lock_draft(conn, link["release_code"])
    retired = retired_targets(conn, release["code"], link["locale"])
    sections = [
        section for section in current_sections(conn, release["branch"], link["locale"])
        if (section["path"], section["fragment"]) not in retired
    ]
    candidates = match(link["context"], sections, limit=limit)
    attach_trace(conn, candidates)
    return {
        "link_code": link_code, "branch": release["branch"], "locale": link["locale"],
        "method": "character_tfidf_cosine_content_seats",
        "dedup": "identical_body_one_seat",
        "seat_limit": limit,
        "eligible_passages": len(sections),
        "seat_count": len(candidates),
        "candidates": candidates,
    }
