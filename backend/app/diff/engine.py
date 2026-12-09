"""Deterministic structural diff engine orchestrating alignment, noise reporting, and scoring."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from app.diff.align import align_with_stats
from app.diff.materiality import load_commercial_keywords, score_change
from app.diff.noise import explain_noise_rules
from app.ingest.extractor import ExtractionResult


class DiffChunk(BaseModel):
    """Single scored diff chunk emitted by the deterministic diff engine."""

    chunk_id: str
    url: str
    section_label: str
    kind: str
    op: Literal["added", "removed", "modified"]
    before_text: str
    after_text: str
    score: float
    numeric_delta: bool
    keyword_delta: bool
    keywords_added: list[str]
    keywords_removed: list[str]
    material: bool


class DiffResult(BaseModel):
    """Complete deterministic diff output across all monitored URLs."""

    chunks: list[DiffChunk]
    material_chunk_ids: list[str]
    noise_report: dict[str, int]
    raw_changed_blocks: int
    short_circuit: bool


def run_diff(snapshot_pairs: Sequence[tuple[ExtractionResult, ExtractionResult]]) -> DiffResult:
    """Compute deterministic DiffResult from (T-1, T0) ExtractionResult pairs."""
    sorted_pairs = sorted(snapshot_pairs, key=lambda pair: pair[0].url)
    keywords = load_commercial_keywords()

    noise_counts: dict[str, int] = defaultdict(int)
    pending_chunks: list[dict[str, object]] = []

    for t_minus_1, t0 in sorted_pairs:
        if t_minus_1.url != t0.url:
            raise ValueError(f"Mismatched snapshot URLs: {t_minus_1.url!r} != {t0.url!r}")

        for rule in ("E1", "E2", "E3"):
            before_counter = Counter(t_minus_1.removed_boilerplate.get(rule, []))
            after_counter = Counter(t0.removed_boilerplate.get(rule, []))
            diff_count = max(
                sum((before_counter - after_counter).values()),
                sum((after_counter - before_counter).values()),
            )
            if diff_count > 0:
                noise_counts[rule] += diff_count

        changes, reorder_count, equal_pairs = align_with_stats(t_minus_1.blocks, t0.blocks)
        if reorder_count > 0:
            noise_counts["N10"] += reorder_count

        for before_block, after_block in equal_pairs:
            if before_block.text != after_block.text:
                for rule_id in explain_noise_rules(
                    before_block.text,
                    after_block.text,
                    before_block.kind,
                ):
                    noise_counts[rule_id] += 1
            elif t_minus_1.raw_texts.get(before_block.block_id) != t0.raw_texts.get(
                after_block.block_id
            ):
                noise_counts["normalize"] += 1

            if (
                before_block.kind == "cta"
                and before_block.href_path == after_block.href_path
                and t_minus_1.cta_raw_hrefs.get(before_block.block_id)
                != t0.cta_raw_hrefs.get(after_block.block_id)
            ):
                noise_counts["N09"] += 1

        for change in changes:
            if (
                change.op == "modified"
                and change.before is not None
                and change.after is not None
                and change.before.kind == "cta"
                and change.before.href_path == change.after.href_path
                and t_minus_1.cta_raw_hrefs.get(change.before.block_id)
                != t0.cta_raw_hrefs.get(change.after.block_id)
            ):
                noise_counts["N09"] += 1

            scored = score_change(change, keywords=keywords)
            if change.op == "removed":
                assert change.before is not None
                section_path = change.before.section_path
                kind = change.before.kind
                before_text = change.before.text
                after_text = ""
            elif change.op == "added":
                assert change.after is not None
                section_path = change.after.section_path
                kind = change.after.kind
                before_text = ""
                after_text = change.after.text
            else:
                assert change.before is not None
                assert change.after is not None
                section_path = change.after.section_path
                kind = change.after.kind
                before_text = change.before.text
                after_text = change.after.text

            section_label = " > ".join(section_path) or "Page top"
            pending_chunks.append(
                {
                    "url": t0.url,
                    "section_label": section_label,
                    "kind": kind,
                    "op": change.op,
                    "before_text": before_text,
                    "after_text": after_text,
                    "score": scored.score,
                    "numeric_delta": scored.numeric_delta,
                    "keyword_delta": scored.keyword_delta,
                    "keywords_added": scored.keywords_added,
                    "keywords_removed": scored.keywords_removed,
                    "material": scored.material,
                }
            )

    chunks = [
        DiffChunk.model_validate({"chunk_id": f"c{idx:02d}", **chunk_data})
        for idx, chunk_data in enumerate(pending_chunks, start=1)
    ]
    material_chunk_ids = [chunk.chunk_id for chunk in chunks if chunk.material]
    sorted_noise_report = dict(sorted(noise_counts.items()))
    raw_changed_blocks = len(chunks) + sum(sorted_noise_report.values())
    short_circuit = len(material_chunk_ids) == 0

    return DiffResult(
        chunks=chunks,
        material_chunk_ids=material_chunk_ids,
        noise_report=sorted_noise_report,
        raw_changed_blocks=raw_changed_blocks,
        short_circuit=short_circuit,
    )


class DiffEngine:
    """Object-oriented wrapper around run_diff()."""

    def run(
        self,
        snapshot_pairs: Sequence[tuple[ExtractionResult, ExtractionResult]],
    ) -> DiffResult:
        """Execute deterministic diff across (T-1, T0) snapshot pairs."""
        return run_diff(snapshot_pairs)
