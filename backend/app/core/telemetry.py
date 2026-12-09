"""Token estimation, prompt budget packing, and frugality savings metrics."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

import tiktoken
from pydantic import BaseModel, ConfigDict

from app.diff.engine import DiffChunk
from app.ingest.extractor import ExtractionResult
from app.llm.schemas import ApprovedSignalInput, ChatMessage, TokenUsage

CALL1_MAX_INPUT_TOKENS = 5000
CALL1_MAX_OUTPUT_TOKENS = 2000
CALL1_MAX_CHUNKS = 24

CALL2_MAX_INPUT_TOKENS = 4000
CALL2_MAX_OUTPUT_TOKENS = 2500
CALL2_MAX_SIGNALS = 6


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("o200k_base")


def estimate_tokens(text: str) -> int:
    """Estimate token count using tiktoken's o200k_base encoding."""
    if not text:
        return 0
    return len(_encoding().encode(text))


def estimate_messages_tokens(messages: Sequence[ChatMessage]) -> int:
    """Estimate total tokens across a sequence of chat messages."""
    return sum(estimate_tokens(m.content) + 4 for m in messages)


def _chunk_wire_line(chunk: DiffChunk) -> str:
    return (
        f'<diff_chunk id="{chunk.chunk_id}" url="{chunk.url}" '
        f'section="{chunk.section_label}" kind="{chunk.kind}" '
        f'op="{chunk.op}" materiality="{chunk.score:.2f}">\n'
        f"<before>{chunk.before_text}</before>\n"
        f"<after>{chunk.after_text}</after>\n"
        f"</diff_chunk>\n"
    )


def pack_chunks_for_classification(
    chunks: Sequence[DiffChunk],
    base_prompt_tokens: int,
    *,
    max_input_tokens: int = CALL1_MAX_INPUT_TOKENS,
    max_chunks: int = CALL1_MAX_CHUNKS,
) -> tuple[list[DiffChunk], list[DiffChunk]]:
    """Select material chunks by (-score, chunk_id) within Call 1 token and count caps."""
    ordered = sorted(chunks, key=lambda c: (-c.score, c.chunk_id))
    included: list[DiffChunk] = []
    overflow: list[DiffChunk] = []
    running_tokens = base_prompt_tokens

    for chunk in ordered:
        chunk_tokens = estimate_tokens(_chunk_wire_line(chunk))
        if len(included) < max_chunks and (running_tokens + chunk_tokens) <= max_input_tokens:
            included.append(chunk)
            running_tokens += chunk_tokens
        else:
            overflow.append(chunk)

    return included, overflow


def _approved_signal_wire_line(sig: ApprovedSignalInput) -> str:
    return (
        f'<signal id="{sig.signal_id}" change_type="{sig.effective_change_type.value}" '
        f'severity="{sig.effective_severity}">\n'
        f"  <headline>{sig.headline}</headline>\n"
        f'  <verified_quote side="before">{sig.before_quote}</verified_quote>\n'
        f'  <verified_quote side="after">{sig.after_quote}</verified_quote>\n'
        f"  <founder_stance>{sig.stance.value}</founder_stance>\n"
        f"  <founder_rationale>{sig.rationale}</founder_rationale>\n"
        f"</signal>\n"
    )


def pack_signals_for_synthesis(
    approved: Sequence[ApprovedSignalInput],
    base_prompt_tokens: int,
    *,
    max_input_tokens: int = CALL2_MAX_INPUT_TOKENS,
    max_signals: int = CALL2_MAX_SIGNALS,
) -> tuple[list[ApprovedSignalInput], list[ApprovedSignalInput]]:
    """Pack approved signals within Call 2 token and signal count caps."""
    included: list[ApprovedSignalInput] = []
    overflow: list[ApprovedSignalInput] = []
    running_tokens = base_prompt_tokens

    for sig in approved:
        sig_tokens = estimate_tokens(_approved_signal_wire_line(sig))
        if len(included) < max_signals and (running_tokens + sig_tokens) <= max_input_tokens:
            included.append(sig)
            running_tokens += sig_tokens
        else:
            overflow.append(sig)

    return included, overflow


class FrugalityMetrics(BaseModel):
    """Conservative clean-text and secondary raw-HTML token savings breakdown."""

    model_config = ConfigDict(extra="forbid")

    naive_tokens_clean: int
    naive_tokens_raw_html: int
    diff_prompt_tokens_est: int
    saved_pct_clean: float
    saved_pct_raw: float


def compute_frugality(
    system_prompt: str,
    positioning_text: str,
    snapshot_pairs: Sequence[tuple[ExtractionResult, ExtractionResult]],
    raw_html_pairs: Sequence[tuple[str, str]],
    rendered_call1_text: str,
    *,
    short_circuit: bool = False,
) -> FrugalityMetrics:
    """Compute naive full-page vs diff-only prompt token savings using o200k_base."""
    clean_parts: list[str] = []
    for t_minus_1, t0 in snapshot_pairs:
        clean_parts.append("\n".join(b.text for b in t_minus_1.blocks))
        clean_parts.append("\n".join(b.text for b in t0.blocks))

    raw_parts: list[str] = []
    for before_html, after_html in raw_html_pairs:
        raw_parts.append(before_html)
        raw_parts.append(after_html)

    base_overhead = system_prompt + "\n" + positioning_text
    naive_clean = estimate_tokens(base_overhead + "\n" + "\n".join(clean_parts))
    naive_raw = estimate_tokens(base_overhead + "\n" + "\n".join(raw_parts))

    if short_circuit:
        return FrugalityMetrics(
            naive_tokens_clean=naive_clean,
            naive_tokens_raw_html=naive_raw,
            diff_prompt_tokens_est=0,
            saved_pct_clean=1.0,
            saved_pct_raw=1.0,
        )

    diff_tokens = estimate_tokens(rendered_call1_text)
    saved_clean = round(1.0 - (diff_tokens / naive_clean), 4) if naive_clean > 0 else 0.0
    saved_raw = round(1.0 - (diff_tokens / naive_raw), 4) if naive_raw > 0 else 0.0

    return FrugalityMetrics(
        naive_tokens_clean=naive_clean,
        naive_tokens_raw_html=naive_raw,
        diff_prompt_tokens_est=diff_tokens,
        saved_pct_clean=saved_clean,
        saved_pct_raw=saved_raw,
    )


class RunTelemetry(BaseModel):
    """Aggregate token and cost summary for a run."""

    model_config = ConfigDict(extra="forbid")

    successful_calls: int = 0
    total_attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cost_eur: float = 0.0

    def add_usage(self, usage: TokenUsage, *, succeeded: bool) -> None:
        """Accumulate token usage across every attempt while preserving €0.00 runtime cost."""
        self.total_attempts += 1
        if succeeded:
            self.successful_calls += 1
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens
        self.reasoning_tokens += usage.reasoning_tokens
        self.cost_eur = 0.0
