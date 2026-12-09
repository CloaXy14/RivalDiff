"""Deterministic block-level sequence alignment and move suppression (zero tokens)."""

from __future__ import annotations

import difflib
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel
from rapidfuzz import fuzz

from app.ingest.extractor import Block

REPLACE_MIN_SIMILARITY: float = 0.5


class RawChange(BaseModel):
    """Single block-level diff operation produced by sequence alignment."""

    op: Literal["added", "removed", "modified"]
    before: Block | None = None
    after: Block | None = None
    similarity: float = 0.0


def drop_moves(changes: list[RawChange]) -> tuple[list[RawChange], int]:
    """Match removed and added blocks with identical comparison keys 1-to-1 as reorders (N10)."""
    removed_by_key: dict[str, list[int]] = defaultdict(list)
    added_by_key: dict[str, list[int]] = defaultdict(list)

    for idx, change in enumerate(changes):
        if change.op == "removed" and change.before is not None:
            removed_by_key[change.before.key].append(idx)
        elif change.op == "added" and change.after is not None:
            added_by_key[change.after.key].append(idx)

    dropped_indices: set[int] = set()
    reorder_count = 0

    for key, rem_indices in removed_by_key.items():
        add_indices = added_by_key.get(key)
        if not add_indices:
            continue
        pair_count = min(len(rem_indices), len(add_indices))
        for k in range(pair_count):
            dropped_indices.add(rem_indices[k])
            dropped_indices.add(add_indices[k])
        reorder_count += pair_count

    remaining = [change for idx, change in enumerate(changes) if idx not in dropped_indices]
    return remaining, reorder_count


def align_with_stats(
    before: list[Block],
    after: list[Block],
) -> tuple[list[RawChange], int, list[tuple[Block, Block]]]:
    """Align two ordered block lists, returning (changes, reorder_count, equal_pairs)."""
    sm = difflib.SequenceMatcher(
        a=[block.key for block in before],
        b=[block.key for block in after],
        autojunk=False,
    )

    raw_changes: list[RawChange] = []
    equal_pairs: list[tuple[Block, Block]] = []

    for opcode, i1, i2, j1, j2 in sm.get_opcodes():
        if opcode == "equal":
            for offset in range(i2 - i1):
                equal_pairs.append((before[i1 + offset], after[j1 + offset]))
            continue
        if opcode == "delete":
            for i in range(i1, i2):
                raw_changes.append(
                    RawChange(op="removed", before=before[i], after=None, similarity=0.0)
                )
            continue
        if opcode == "insert":
            for j in range(j1, j2):
                raw_changes.append(
                    RawChange(op="added", before=None, after=after[j], similarity=0.0)
                )
            continue

        # "replace": greedy same-kind pairing ordered deterministically.
        left = before[i1:i2]
        right = after[j1:j2]
        candidates = sorted(
            (
                (fuzz.ratio(left_block.key, right_block.key) / 100.0, left_block, right_block)
                for left_block in left
                for right_block in right
                if left_block.kind == right_block.kind
            ),
            key=lambda item: (-item[0], item[1].block_id, item[2].block_id),
        )

        used_left: set[str] = set()
        used_right: set[str] = set()
        for sim, left_block, right_block in candidates:
            if (
                sim >= REPLACE_MIN_SIMILARITY
                and left_block.block_id not in used_left
                and right_block.block_id not in used_right
            ):
                raw_changes.append(
                    RawChange(
                        op="modified",
                        before=left_block,
                        after=right_block,
                        similarity=sim,
                    )
                )
                used_left.add(left_block.block_id)
                used_right.add(right_block.block_id)

        for left_block in left:
            if left_block.block_id not in used_left:
                raw_changes.append(
                    RawChange(op="removed", before=left_block, after=None, similarity=0.0)
                )
        for right_block in right:
            if right_block.block_id not in used_right:
                raw_changes.append(
                    RawChange(op="added", before=None, after=right_block, similarity=0.0)
                )

    filtered_changes, reorder_count = drop_moves(raw_changes)

    before_index = {block.block_id: idx for idx, block in enumerate(before)}
    after_index = {block.block_id: idx for idx, block in enumerate(after)}

    def _sort_key(change: RawChange) -> tuple[int, int, int]:
        if change.before is not None:
            primary = before_index[change.before.block_id]
            side = 0
            secondary = after_index[change.after.block_id] if change.after is not None else 0
            return (primary, side, secondary)
        if change.after is None:
            raise ValueError("RawChange must have at least one of before or after")
        primary = after_index[change.after.block_id]
        return (primary, 1, primary)

    sorted_changes = sorted(filtered_changes, key=_sort_key)
    return sorted_changes, reorder_count, equal_pairs


def align(before: list[Block], after: list[Block]) -> list[RawChange]:
    """Align two ordered block lists into deterministic RawChange items."""
    changes, _, _ = align_with_stats(before, after)
    return changes
