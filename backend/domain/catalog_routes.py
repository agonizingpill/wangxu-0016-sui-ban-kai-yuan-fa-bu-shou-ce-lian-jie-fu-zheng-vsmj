"""Manage branch registration, offline guide exports and anchor attestations."""
from fastapi import APIRouter, Depends, Path

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain import anchor_attestations, branch_registry, guide_index
from domain.contracts import AnchorProof, BranchInput, GuideInput, Locale

router = APIRouter(tags=["离线手册目录"])


@router.post("/branches", status_code=201)
def new_branch(body: BranchInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return branch_registry.register(conn, body)


@router.get("/branches/{branch}/passages")
def passages(branch: str, locale: Locale, _actor=Depends(allow())):
    with transaction() as conn:
        branch_registry.find_branch(conn, branch)
        return {"passages": guide_index.current_sections(conn, branch, locale)}


@router.get("/content/{content_sha256}/occurrences")
def content_occurrences(
    content_sha256: str = Path(pattern=r"^[0-9a-f]{64}$"),
    _actor=Depends(allow()),
):
    """Trace every path and revision that publishes one exact passage body."""
    with transaction() as conn:
        rows = guide_index.content_occurrences(conn, content_sha256)
    if not rows:
        raise DomainError(404, "No guide passage with this content digest")
    return {"content_sha256": content_sha256, "count": len(rows), "occurrences": rows}


@router.post("/guide-exports", status_code=201)
def guide_export(body: GuideInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return guide_index.install(conn, body)


@router.post("/passages/{section_id}/attestations", status_code=201)
def attest(section_id: int, body: AnchorProof, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return anchor_attestations.attest(conn, section_id, body, actor["username"])
