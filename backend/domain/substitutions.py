"""Persist only maintainer-confirmed results from the correct link's ranking job."""
from core.errors import DomainError
from domain.branch_registry import require_maintainer
from domain.guide_index import get_section
from domain.release_register import lock_draft
from domain.replacement_rules import ensure_target
from domain.retired_links import get_link


def confirm(conn, link_code, approval, actor):
    link = get_link(conn, link_code)
    release, branch = lock_draft(conn, link["release_code"])
    require_maintainer(branch, actor)
    section = get_section(conn, approval.section_id)
    ensure_target(conn, release, link, section)
    job = conn.execute("SELECT kind,status,result FROM jobs WHERE id=%s", (approval.ranking_job,)).fetchone()
    if not job or job["kind"] != "rank_handbook_passages" or job["status"] != "succeeded":
        raise DomainError(409, "A succeeded shortlist job is required")
    result = job["result"]
    if result["link_code"] != link_code or not job_covers_section(result, section):
        raise DomainError(409, "This verified anchor was outside the retired link's shortlist")

    return conn.execute(
        """
        INSERT INTO link_substitutions(link_code,section_id,ranking_job,confirmed_by,rationale)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (link_code) DO UPDATE SET
            section_id=excluded.section_id,ranking_job=excluded.ranking_job,
            confirmed_by=excluded.confirmed_by,rationale=excluded.rationale,confirmed_at=now()
        RETURNING *
        """,
        (link_code, section["id"], approval.ranking_job, actor, approval.rationale),
    ).fetchone()


def selected(conn, link_code):
    return conn.execute("SELECT * FROM link_substitutions WHERE link_code=%s", (link_code,)).fetchone()


def selected_map(conn, release_code):
    """All confirmations of a release keyed by retired link code (checklist view)."""
    rows = conn.execute(
        """
        SELECT s.* FROM link_substitutions s
        JOIN retired_links l ON l.code=s.link_code
        WHERE l.release_code=%s
        """, (release_code,),
    ).fetchall()
    return {row["link_code"]: row for row in rows}


def job_covers_section(result, section):
    """A section is shortlisted when it is a seat primary or any grouped occurrence.

    Seats collapse identical bodies, so the maintainer may confirm either the
    representative landing or one of the other path/version occurrences.
    """
    for seat in result.get("candidates", []):
        coordinates = [(seat.get("section_id"), seat.get("document_sha256"))]
        coordinates.extend(
            (occurrence.get("section_id"), occurrence.get("document_sha256"))
            for occurrence in seat.get("occurrences", [])
        )
        if (section["id"], section["document_sha256"]) in coordinates:
            return True
    return False
