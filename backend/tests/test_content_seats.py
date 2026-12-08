"""Contract tests for content-seat deduplication in the re-verification shortlist.

These tests need no database: they exercise the pure ranking/grouping engine
that the API and worker build their checklists from.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domain.passage_similarity import (  # noqa: E402
    body_digest,
    match,
    rank_many,
)

BODY = "从 2.4 版本恢复同步游标前，先备份检查点文件并记录存储桶版本。恢复任务生成新的批次凭据。"
OTHER = "通过锁定 Rivercopy 的二进制包版本稳定文档导出环境。记录镜像摘要交给当班值守。"
CONTEXT = "升级前备份同步游标检查点文件，记录存储桶版本，再用批次凭据恢复同步游标。"


def section(sid, path, fragment, passage=BODY, heading="迁移游标检查点", revision="rev0001"):
    return {
        "id": sid, "path": path, "fragment": fragment, "heading": heading,
        "passage": passage, "passage_sha256": body_digest(passage),
        "document_sha256": "d" * 64, "source_revision": revision, "checked_by": None,
    }


def test_identical_body_at_different_paths_is_one_seat_with_all_occurrences():
    sections = [
        section(1, "/guide/ops/migration.md", "checkpoint-resume"),
        section(2, "/guide/copy/migration.md", "checkpoint-resume"),
        section(3, "/guide/copy/line.md", "checkpoint-resume", heading="副本迁移说明"),
    ]
    seats = match(CONTEXT, sections, limit=6)
    assert len(seats) == 1
    seat = seats[0]
    assert seat["content_sha256"] == body_digest(BODY)
    assert seat["seat_id"] == f"seat-{body_digest(BODY)[:16]}"
    assert seat["occurrence_count"] == 3
    assert seat["path_count"] == 3
    assert {o["section_id"] for o in seat["occurrences"]} == {1, 2, 3}
    # The historical candidate keys still describe the primary landing.
    assert seat["section_id"] in {1, 2, 3}
    assert seat["passage_sha256"] == seat["content_sha256"]


def test_edited_body_or_different_steps_is_a_distinct_seat():
    sections = [
        section(1, "/guide/ops/migration.md", "checkpoint-resume"),
        section(2, "/guide/copy/migration.md", "checkpoint-resume"),
        section(3, "/guide/ops/migration-v2.md", "checkpoint-resume",
                passage=BODY + " 恢复后额外校验游标序号并写入审计。"),
        section(4, "/guide/ops/pin.md", "pin-package", passage=OTHER, heading="包版本钉住"),
    ]
    seats = match(CONTEXT, sections, limit=6)
    keys = {s["content_sha256"] for s in seats}
    assert body_digest(BODY) in keys
    assert body_digest(BODY + " 恢复后额外校验游标序号并写入审计。") in keys
    assert body_digest(OTHER) in keys
    assert len(seats) == 3
    shared = next(s for s in seats if s["content_sha256"] == body_digest(BODY))
    assert shared["occurrence_count"] == 2


def test_top_six_counts_seats_not_copies():
    sections = [section(1, "/guide/original/migration.md", "checkpoint-resume")]
    # Five identical copies would previously fill the whole shortlist.
    for j in range(5):
        sections.append(section(10 + j, f"/guide/copy/c{j}.md", "checkpoint-resume"))
    # Seven distinct other passages.
    for j in range(7):
        sections.append(section(100 + j, f"/guide/chapter/p{j}.md", f"step-{j}",
                                passage=f"互不相同的迁移步骤正文编号 {j}，包含独立操作与校验。" * 2,
                                heading=f"步骤{j}"))
    seats = match(BODY, sections, limit=6)
    assert len(seats) == 6
    assert seats[0]["content_sha256"] == body_digest(BODY)
    assert seats[0]["occurrence_count"] == 6


def test_retry_same_batch_is_deterministic_and_adds_no_seats():
    sections = [
        section(1, "/guide/ops/migration.md", "checkpoint-resume"),
        section(2, "/guide/copy/migration.md", "checkpoint-resume"),
        section(3, "/guide/ops/pin.md", "pin-package", passage=OTHER, heading="包版本钉住"),
    ]
    first = match(CONTEXT, sections)
    for _ in range(3):
        again = match(CONTEXT, sections)
        assert [s["seat_id"] for s in again] == [s["seat_id"] for s in first]
        assert [s["section_id"] for s in again] == [s["section_id"] for s in first]
        assert [[o["section_id"] for o in s["occurrences"]] for s in again] == \
               [[o["section_id"] for o in s["occurrences"]] for s in first]


def test_rank_many_shares_index_and_matches_single_match():
    sections = [
        section(1, "/guide/ops/migration.md", "checkpoint-resume"),
        section(2, "/guide/copy/migration.md", "checkpoint-resume"),
        section(3, "/guide/ops/pin.md", "pin-package", passage=OTHER, heading="包版本钉住"),
    ]
    contexts = [CONTEXT, "包版本镜像摘要与当班值守记录"]
    batched = rank_many(contexts, sections)
    assert len(batched) == 2
    assert [s["seat_id"] for s in batched[0]] == [s["seat_id"] for s in match(contexts[0], sections)]
    assert batched[0][0]["content_sha256"] == body_digest(BODY)


def test_scale_600_sections_160_links_fast_and_capped():
    import time

    shared = BODY
    sections = []
    for i in range(60):
        for j in range(10):
            if i < 12 and j == 0:
                heading, passage = "迁移游标检查点总说明", shared
            else:
                heading = f"第{i}章第{j}节迁移步骤"
                passage = (f"第{i}章第{j}节的独立迁移步骤描述，包含编号 {i}-{j} "
                           "的操作细节、前置检查与校验要求。")
            sections.append({
                "id": i * 10 + j + 1, "path": f"/guide/book/chapter-{i:02d}.md",
                "fragment": f"sec-{j:02d}", "heading": heading, "passage": passage,
                "passage_sha256": body_digest(passage), "document_sha256": "d" * 64,
                "source_revision": f"b{i:07d}", "checked_by": None,
            })
    contexts = [
        (f"迁移恢复步骤{k}：备份同步游标检查点文件，记录存储桶版本，用批次凭据恢复，并校验游标序号。"
         if k < 40 else
         f"第{k % 60}章第{k % 10}节独立迁移步骤的操作细节，包含编号 {k} 的前置检查、回滚与校验要求。")
        for k in range(160)
    ]
    started = time.perf_counter()
    results = rank_many(contexts, sections, limit=6)
    elapsed = time.perf_counter() - started
    assert elapsed < 60
    assert len(results) == 160
    assert all(len(seats) <= 6 for seats in results)
    top = results[0][0]
    assert top["content_sha256"] == body_digest(shared)
    assert top["occurrence_count"] == 12
    assert top["path_count"] == 12
    # Rebuild is identical.
    again = rank_many(contexts, sections, limit=6)
    assert [[s["seat_id"] for s in seats] for seats in again] == \
           [[s["seat_id"] for s in seats] for seats in results]
