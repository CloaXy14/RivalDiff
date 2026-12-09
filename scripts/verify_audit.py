#!/usr/bin/env python3
"""Standalone CLI verifier for RivalDiff SHA-256 hash-chained audit logs."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def canonical_json(obj: dict[str, Any]) -> str:
    """Serialize an event dictionary into canonical UTF-8 JSON with sorted keys."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def verify_audit_payload(data: Any) -> tuple[bool, str]:
    """Verify hash chain continuity, canonical event digests, and chain_head."""
    if not isinstance(data, dict):
        return False, "Audit JSON root must be an object."

    events = data.get("events")
    if not isinstance(events, list) or len(events) == 0:
        return False, "Audit JSON must contain a non-empty 'events' list."

    prev_hash = "0" * 64
    for expected_seq, event in enumerate(events, start=1):
        if not isinstance(event, dict):
            return False, f"Event at index {expected_seq - 1} is not an object."

        seq = event.get("seq")
        if isinstance(seq, bool) or seq != expected_seq:
            return False, f"Expected seq={expected_seq}, got {seq!r}."

        event_prev = event.get("prev_hash")
        if event_prev != prev_hash:
            return (
                False,
                f"Seq {expected_seq} prev_hash mismatch: expected {prev_hash}, got {event_prev!r}.",
            )

        event_without_hash = {k: v for k, v in event.items() if k != "hash"}
        digest_input = f"{prev_hash}{canonical_json(event_without_hash)}"
        expected_hash = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()

        actual_hash = event.get("hash")
        if actual_hash != expected_hash:
            return (
                False,
                f"Seq {expected_seq} hash mismatch: expected {expected_hash}, got {actual_hash!r}.",
            )

        prev_hash = expected_hash

    chain_head = data.get("chain_head")
    if chain_head != prev_hash:
        return False, f"chain_head mismatch: expected {prev_hash}, got {chain_head!r}."

    return True, f"OK: verified {len(events)} events; chain_head={prev_hash}"


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning 0 on valid audit chain and 1 on failure."""
    parser = argparse.ArgumentParser(
        description="Verify the SHA-256 hash chain of an exported RivalDiff audit.json file."
    )
    parser.add_argument("audit_file", type=Path, help="Path to exported audit JSON file")
    args = parser.parse_args(argv)

    try:
        raw_text = args.audit_file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: cannot read {args.audit_file}: {exc}", file=sys.stderr)
        return 1

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        print(f"ERROR: invalid JSON in {args.audit_file}: {exc}", file=sys.stderr)
        return 1

    ok, message = verify_audit_payload(data)
    if ok:
        print(message)
        return 0
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
