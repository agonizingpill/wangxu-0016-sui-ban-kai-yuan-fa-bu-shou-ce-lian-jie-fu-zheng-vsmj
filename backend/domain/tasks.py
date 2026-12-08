"""Dispatch durable offline handbook recommendation tasks."""
from core.errors import DomainError
from domain import checklist
from domain.ranking_jobs import rank


def run(conn, kind, payload):
    if kind == "rank_handbook_passages":
        return rank(conn, payload["link_code"])
    if kind == "build_release_checklist":
        return checklist.run_job(conn, payload["release_code"])
    raise DomainError(422, "Unknown handbook release job")
