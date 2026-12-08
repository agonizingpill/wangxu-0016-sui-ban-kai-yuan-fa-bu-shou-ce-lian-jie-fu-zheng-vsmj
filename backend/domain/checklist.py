"""Build the whole-release re-verification checklist in one pass.

All current passages of the release branch are vectorized once per locale and
every retired-link context is scored against that shared index.  The resulting
checklist is a list of content seats per link (same-body copies share one
seat), which keeps a 600-section / 160-link book comfortably inside the
60-second acceptance window.  The computation is read-only and deterministic:
rebuilding or retrying the same batch returns the same seats and never creates
additional seats or records.
"""
from core.jobs import enqueue
from domain.guide_index import content_occurrences_for_keys, current_sections
from domain.passage_similarity import SEAT_LIMIT, rank_many
from domain.release_register import get_release
from domain.retired_links import list_for_release, retired_targets
from domain.substitutions import selected_map


def request_job(conn, release_code):
    get_release(conn, release_code)
    return enqueue(conn, "build_release_checklist", {"release_code": release_code})


def run_job(conn, release_code, *, limit=SEAT_LIMIT):
    return build_for_release(conn, release_code, limit=limit)


def _confirmation_brief(approval):
    if approval is None:
        return None
    return {
        "section_id": approval["section_id"],
        "ranking_job": approval["ranking_job"],
        "confirmed_by": approval["confirmed_by"],
        "rationale": approval["rationale"],
        "confirmed_at": approval["confirmed_at"].isoformat() if approval.get("confirmed_at") else None,
    }


def build_for_release(conn, release_code, *, limit=SEAT_LIMIT, attach_trace=True):
    release = get_release(conn, release_code)
    links = list_for_release(conn, release_code)
    approvals = selected_map(conn, release_code)

    entries = []
    corpus_size = 0
    locales = sorted({link["locale"] for link in links})
    for locale in locales:
        locale_links = [link for link in links if link["locale"] == locale]
        sections = current_sections(conn, release["branch"], locale)
        corpus_size += len(sections)
        retired = retired_targets(conn, release_code, locale)
        corpus = [
            section for section in sections
            if (section["path"], section["fragment"]) not in retired
        ]
        seat_lists = rank_many([link["context"] for link in locale_links], corpus, limit=limit)

        trace_map = {}
        if attach_trace:
            keys = sorted({
                seat["content_sha256"]
                for seats in seat_lists for seat in seats
            })
            trace_map = content_occurrences_for_keys(conn, keys)

        for link, seats in zip(locale_links, seat_lists, strict=True):
            if attach_trace:
                for seat in seats:
                    seat["trace_occurrences"] = trace_map.get(seat["content_sha256"], [])
            entries.append({
                "link_code": link["code"],
                "locale": link["locale"],
                "old_path": link["old_path"],
                "old_fragment": link["old_fragment"],
                "context": link["context"],
                "confirmation": _confirmation_brief(approvals.get(link["code"])),
                "candidate_count": len(seats),
                "candidates": seats,
            })

    return {
        "release": release_code,
        "branch": release["branch"],
        "version": release["version"],
        "state": release["state"],
        "method": "character_tfidf_cosine_content_seats",
        "dedup": "identical_body_one_seat",
        "seat_limit": limit,
        "link_count": len(links),
        "corpus_size": corpus_size,
        "links": entries,
    }
