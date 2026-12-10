import * as Dialog from "@radix-ui/react-dialog";
import * as RadioGroup from "@radix-ui/react-radio-group";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ByokModal } from "../components/ByokModal";
import { CounterInterpretation } from "../components/CounterInterpretation";
import { DiffView } from "../components/DiffView";
import { EvidenceBadge } from "../components/EvidenceBadge";
import { ProviderBadge } from "../components/ProviderBadge";
import { RationaleInput } from "../components/RationaleInput";
import { SignalCard } from "../components/SignalCard";
import { StanceSelector } from "../components/StanceSelector";
import { Stepper } from "../components/Stepper";
import {
  ApiError,
  promoteChunk,
  putGutVerdict,
  putSignalDecision,
  retryClassification,
  submitDecisions,
  synthesizeRun,
  useRunQuery,
} from "../lib/api";
import { useByok } from "../lib/byok";
import { countWords, humanizeEnum, partialRatio } from "../lib/format";
import {
  ChangeTypeSchema,
  GENERIC_RATIONALES,
  SeveritySchema,
  type ChangeType,
  type Decision,
  type DiffChunk,
  type GutVerdict,
  type RunDetail,
  type Severity,
  type Signal,
  type Stance,
  type Verdict,
} from "../lib/schemas";

interface SignalDraftForm {
  verdict: Verdict | null;
  stance: Stance | null;
  rationale: string;
  overrideChangeType: ChangeType | "";
  overrideSeverity: Severity | "";
  manuallyVerifiedQuote: boolean;
}

interface OptimisticGut {
  gut_verdict: GutVerdict | null;
  gut_skipped: boolean;
  gut_at: string | null;
}

const GUT_TO_VERDICT: Record<string, Verdict> = {
  threat: "material_threat",
  material_threat: "material_threat",
  noise: "ignore_noise",
  ignore_noise: "ignore_noise",
  unsure: "needs_more_evidence",
  needs_more_evidence: "needs_more_evidence",
};

const VERDICT_OPTIONS: ReadonlyArray<{
  value: Verdict;
  label: string;
  description: string;
}> = [
  {
    value: "material_threat",
    label: "Material threat",
    description: "Requires a strategic stance and feeds into Call #2 drafts.",
  },
  {
    value: "ignore_noise",
    label: "Ignore / noise",
    description: "Not relevant to our ICP or positioning; excluded from outputs.",
  },
  {
    value: "needs_more_evidence",
    label: "Needs more evidence",
    description: "Defer action and generate a concrete verification checklist.",
  },
];

function emptyForm(decision?: Decision): SignalDraftForm {
  return {
    verdict: decision?.verdict ?? null,
    stance: decision?.stance ?? null,
    rationale: decision?.rationale ?? "",
    overrideChangeType: decision?.override_change_type ?? "",
    overrideSeverity: decision?.override_severity ?? "",
    manuallyVerifiedQuote: decision?.manually_verified_quote ?? false,
  };
}

function buildAiText(signal: Signal): string {
  const reasoning = signal.llm.reasoning ?? "";
  const counter = signal.llm.counter_interpretation?.why_you_might_ignore_this ?? "";
  return `${reasoning} ${counter}`.trim();
}

function validateRationale(
  rationale: string,
  aiText = "",
  founderCreated = false,
): string | null {
  if (rationale.length > 280) {
    return "Keep rationale within 280 characters.";
  }
  const trimmed = rationale.trim();
  const words = countWords(rationale);
  if (
    rationale.length < 20 ||
    words < 5 ||
    GENERIC_RATIONALES.has(trimmed.toLowerCase())
  ) {
    return "Explain your reasoning in one real sentence (5+ words, 20–280 characters).";
  }
  const trimmedAi = aiText.trim();
  if (
    !founderCreated &&
    trimmedAi.length > 0 &&
    partialRatio(rationale, trimmedAi) >= 85
  ) {
    return "Use your own words: why does this fit your buyers?";
  }
  return null;
}

function formatGutLabel(gutVerdict: GutVerdict | null, gutSkipped: boolean): string {
  if (gutSkipped) {
    return "Blind step skipped";
  }
  if (!gutVerdict) {
    return "";
  }
  if (gutVerdict === "threat") {
    return "Threat";
  }
  if (gutVerdict === "noise") {
    return "Noise";
  }
  if (gutVerdict === "unsure") {
    return "Unsure";
  }
  return humanizeEnum(gutVerdict);
}

export default function Gate() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { getHeaders } = useByok();

  const { data: run, isLoading, error, refetch } = useRunQuery(id);

  const [selectedSignalId, setSelectedSignalId] = useState<string | null>(null);
  const [selectedManualChunkId, setSelectedManualChunkId] = useState<string | null>(null);
  const [optimisticGutBySignal, setOptimisticGutBySignal] = useState<
    Record<string, OptimisticGut>
  >({});
  const [formsBySignal, setFormsBySignal] = useState<
    Record<string, SignalDraftForm>
  >({});
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [attemptedSave, setAttemptedSave] = useState(false);
  const [gutError, setGutError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [verdictError, setVerdictError] = useState<string | null>(null);
  const [stanceError, setStanceError] = useState<string | null>(null);
  const [promoteNotice, setPromoteNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [isSavingGut, setIsSavingGut] = useState(false);
  const [isSavingDecision, setIsSavingDecision] = useState(false);
  const [promotingChunkId, setPromotingChunkId] = useState<string | null>(null);
  const [isSubmittingAll, setIsSubmittingAll] = useState(false);
  const [isRetryingAi, setIsRetryingAi] = useState(false);
  const [submitModalOpen, setSubmitModalOpen] = useState(false);

  const signalOpenedAtRef = useRef<number>(Date.now());

  const decisionMap = useMemo(() => {
    const map = new Map<string, Decision>();
    for (const dec of run?.decisions ?? []) {
      map.set(dec.signal_id, dec);
    }
    return map;
  }, [run?.decisions]);

  const activeSignal: Signal | null = useMemo(() => {
    if (!run || run.signals.length === 0) {
      return null;
    }
    if (selectedSignalId) {
      const found = run.signals.find((s) => s.signal_id === selectedSignalId);
      if (found) {
        return found;
      }
    }
    const firstUndecided = run.signals.find(
      (s) => !decisionMap.get(s.signal_id)?.decided_at,
    );
    return firstUndecided ?? run.signals[0];
  }, [decisionMap, run, selectedSignalId]);

  const activeSignalId = activeSignal?.signal_id ?? null;

  useEffect(() => {
    signalOpenedAtRef.current = Date.now();
    setAttemptedSave(false);
    setSaveError(null);
    setVerdictError(null);
    setStanceError(null);
    setGutError(null);
  }, [activeSignalId]);

  const unclaimedMaterialChunks: DiffChunk[] = useMemo(() => {
    if (!run) {
      return [];
    }
    const claimed = new Set(run.signals.flatMap((s) => s.chunk_ids));
    const unlistedIds = new Set([
      ...run.diff.uncovered_chunk_ids,
      ...run.diff.overflow_chunk_ids,
      ...run.diff.unclassified_chunk_ids,
    ]);
    return run.diff.chunks.filter(
      (chunk) =>
        !claimed.has(chunk.chunk_id) &&
        (chunk.material || unlistedIds.has(chunk.chunk_id)),
    );
  }, [run]);

  const allMaterialChunks: DiffChunk[] = useMemo(() => {
    if (!run) {
      return [];
    }
    return run.diff.chunks.filter((chunk) => chunk.material);
  }, [run]);

  const activeManualChunk: DiffChunk | null = useMemo(() => {
    if (allMaterialChunks.length === 0) {
      return null;
    }
    if (selectedManualChunkId) {
      const found = allMaterialChunks.find(
        (chunk) => chunk.chunk_id === selectedManualChunkId,
      );
      if (found) {
        return found;
      }
    }
    return allMaterialChunks[0];
  }, [allMaterialChunks, selectedManualChunkId]);

  const decidedCount = useMemo(() => {
    if (!run) {
      return 0;
    }
    return run.signals.filter((s) => Boolean(decisionMap.get(s.signal_id)?.decided_at))
      .length;
  }, [decisionMap, run]);

  const isLlmUnavailable = run?.state === "LLM_UNAVAILABLE";
  const isDecisionsSubmitted = run?.state === "DECISIONS_SUBMITTED";
  const isPostGateState =
    run?.state === "DECISIONS_SUBMITTED" ||
    run?.state === "SYNTHESIZING" ||
    run?.state === "AWAITING_DRAFT_REVIEW" ||
    run?.state === "COMPLETED" ||
    run?.state === "COMPLETED_NO_ACTION";
  const isEditable = run?.state === "AWAITING_HUMAN_REVIEW";

  const activeDecision = activeSignal
    ? decisionMap.get(activeSignal.signal_id)
    : undefined;
  const activeOptimisticGut = activeSignal
    ? optimisticGutBySignal[activeSignal.signal_id]
    : undefined;

  const effectiveGutVerdict =
    activeOptimisticGut?.gut_verdict ?? activeDecision?.gut_verdict ?? null;
  const effectiveGutSkipped =
    activeOptimisticGut?.gut_skipped ?? activeDecision?.gut_skipped ?? false;
  const effectiveGutAt =
    activeOptimisticGut?.gut_at ?? activeDecision?.gut_at ?? null;

  const isStepAResolved = Boolean(
    effectiveGutVerdict ||
      effectiveGutSkipped ||
      effectiveGutAt ||
      activeDecision?.decided_at,
  );
  const isGutLocked =
    !isEditable || Boolean(activeDecision?.decided_at) || isSavingGut;

  const currentForm: SignalDraftForm = useMemo(() => {
    if (!activeSignal) {
      return emptyForm();
    }
    return formsBySignal[activeSignal.signal_id] ?? emptyForm(activeDecision);
  }, [activeDecision, activeSignal, formsBySignal]);

  const updateCurrentForm = useCallback(
    (patch: Partial<SignalDraftForm>) => {
      if (!activeSignal) {
        return;
      }
      setFormsBySignal((prev) => {
        const base = prev[activeSignal.signal_id] ?? emptyForm(activeDecision);
        return {
          ...prev,
          [activeSignal.signal_id]: {
            ...base,
            ...patch,
          },
        };
      });
    },
    [activeDecision, activeSignal],
  );

  const handleRecordGut = useCallback(
    async (payload: { gut_verdict?: GutVerdict | null; gut_skipped?: boolean }) => {
      if (!id || !activeSignal || isGutLocked) {
        return;
      }
      setGutError(null);
      setIsSavingGut(true);
      try {
        const res = await putGutVerdict(id, activeSignal.signal_id, payload);
        setOptimisticGutBySignal((prev) => ({
          ...prev,
          [activeSignal.signal_id]: {
            gut_verdict: res.gut_verdict,
            gut_skipped: res.gut_skipped,
            gut_at: res.gut_at,
          },
        }));

        queryClient.setQueryData<RunDetail>(["run", id], (prev) => {
          if (!prev) {
            return prev;
          }
          const idx = prev.decisions.findIndex(
            (d) => d.signal_id === activeSignal.signal_id,
          );
          const updatedDecision: Decision =
            idx >= 0
              ? {
                  ...prev.decisions[idx],
                  gut_verdict: res.gut_verdict,
                  gut_skipped: res.gut_skipped,
                  gut_at: res.gut_at,
                }
              : {
                  run_id: id,
                  signal_id: activeSignal.signal_id,
                  gut_verdict: res.gut_verdict,
                  gut_skipped: res.gut_skipped,
                  gut_at: res.gut_at,
                  verdict: null,
                  stance: null,
                  rationale: null,
                  override_change_type: null,
                  override_severity: null,
                  manually_verified_quote: false,
                  time_on_signal_ms: 0,
                  decided_at: null,
                };
          const nextDecisions =
            idx >= 0
              ? prev.decisions.map((d, i) => (i === idx ? updatedDecision : d))
              : [...prev.decisions, updatedDecision];
          return {
            ...prev,
            decisions: nextDecisions,
          };
        });
        void queryClient.invalidateQueries({ queryKey: ["run", id] });
      } catch (err) {
        setGutError(
          err instanceof Error ? err.message : "Failed to save gut verdict.",
        );
      } finally {
        setIsSavingGut(false);
      }
    },
    [activeSignal, id, isGutLocked, queryClient],
  );

  const activeAiText = useMemo(
    () => (activeSignal ? buildAiText(activeSignal) : ""),
    [activeSignal],
  );

  const handleSaveDecision = useCallback(async () => {
    if (!id || !run || !activeSignal || !isEditable || isSavingDecision) {
      return;
    }

    setAttemptedSave(true);
    setSaveError(null);
    setVerdictError(null);
    setStanceError(null);

    if (!currentForm.verdict) {
      setVerdictError("Select a verdict for this signal.");
      return;
    }

    if (
      !activeSignal.grounded &&
      currentForm.verdict === "material_threat" &&
      !currentForm.manuallyVerifiedQuote
    ) {
      setVerdictError(
        "This quote wasn't found in the source. Check the diff first.",
      );
      return;
    }

    if (currentForm.verdict === "material_threat" && !currentForm.stance) {
      setStanceError("A stance is required for a Material Threat.");
      return;
    }

    const rationaleValidation = validateRationale(
      currentForm.rationale,
      activeAiText,
      activeSignal.founder_created,
    );
    if (rationaleValidation) {
      return;
    }

    const elapsedMs = Math.max(0, Date.now() - signalOpenedAtRef.current);
    setIsSavingDecision(true);

    try {
      const saved = await putSignalDecision(id, activeSignal.signal_id, {
        verdict: currentForm.verdict,
        stance:
          currentForm.verdict === "material_threat" ? currentForm.stance : null,
        rationale: currentForm.rationale,
        override_change_type: currentForm.overrideChangeType || null,
        override_severity: currentForm.overrideSeverity || null,
        manually_verified_quote: currentForm.manuallyVerifiedQuote,
        time_on_signal_ms: elapsedMs,
      });

      queryClient.setQueryData<RunDetail>(["run", id], (prev) => {
        if (!prev) {
          return prev;
        }
        const idx = prev.decisions.findIndex(
          (d) => d.signal_id === activeSignal.signal_id,
        );
        const nextDecisions =
          idx >= 0
            ? prev.decisions.map((d, i) => (i === idx ? saved : d))
            : [...prev.decisions, saved];
        return {
          ...prev,
          decisions: nextDecisions,
        };
      });

      const currentIdx = run.signals.findIndex(
        (s) => s.signal_id === activeSignal.signal_id,
      );
      const nextUndecided = run.signals.find((s, idx) => {
        if (s.signal_id === activeSignal.signal_id) {
          return false;
        }
        if (idx <= currentIdx) {
          return false;
        }
        return !decisionMap.get(s.signal_id)?.decided_at;
      }) ??
        run.signals.find((s) => {
          if (s.signal_id === activeSignal.signal_id) {
            return false;
          }
          return !decisionMap.get(s.signal_id)?.decided_at;
        });

      if (nextUndecided) {
        setSelectedSignalId(nextUndecided.signal_id);
      }
      setAttemptedSave(false);
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Failed to save decision.",
      );
    } finally {
      setIsSavingDecision(false);
    }
  }, [
    activeAiText,
    activeSignal,
    currentForm,
    decisionMap,
    id,
    isEditable,
    isSavingDecision,
    queryClient,
    run,
  ]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        submitModalOpen ||
        document.querySelector('[role="dialog"]') !== null
      ) {
        return;
      }

      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        if (isStepAResolved && isEditable && activeSignal) {
          event.preventDefault();
          void handleSaveDecision();
        }
        return;
      }

      if (event.ctrlKey || event.metaKey || event.altKey) {
        return;
      }

      const target = event.target;
      if (
        target instanceof HTMLElement &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      if (!activeSignal || isGutLocked) {
        return;
      }

      if (event.key === "1") {
        event.preventDefault();
        void handleRecordGut({ gut_verdict: "threat", gut_skipped: false });
      } else if (event.key === "2") {
        event.preventDefault();
        void handleRecordGut({ gut_verdict: "noise", gut_skipped: false });
      } else if (event.key === "3") {
        event.preventDefault();
        void handleRecordGut({ gut_verdict: "unsure", gut_skipped: false });
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    activeSignal,
    handleRecordGut,
    handleSaveDecision,
    isEditable,
    isGutLocked,
    isStepAResolved,
    submitModalOpen,
  ]);

  const handlePromoteChunk = async (chunkId: string) => {
    if (!id || !run) {
      return;
    }
    setPromoteNotice(null);
    if (run.state !== "AWAITING_HUMAN_REVIEW") {
      setPromoteNotice(
        "AI classification is currently unavailable. Retry AI classification or add a free BYOK key first so the run enters AWAITING_HUMAN_REVIEW before promoting chunks.",
      );
      return;
    }

    setPromotingChunkId(chunkId);
    try {
      const promoted = await promoteChunk(id, chunkId);
      queryClient.setQueryData<RunDetail>(["run", id], (prev) => {
        if (!prev) {
          return prev;
        }
        const exists = prev.signals.some(
          (s) => s.signal_id === promoted.signal_id,
        );
        return {
          ...prev,
          signals: exists ? prev.signals : [...prev.signals, promoted],
          diff: {
            ...prev.diff,
            uncovered_chunk_ids: prev.diff.uncovered_chunk_ids.filter(
              (cid) => cid !== chunkId,
            ),
            overflow_chunk_ids: prev.diff.overflow_chunk_ids.filter(
              (cid) => cid !== chunkId,
            ),
            unclassified_chunk_ids: prev.diff.unclassified_chunk_ids.filter(
              (cid) => cid !== chunkId,
            ),
          },
        };
      });
      setSelectedSignalId(promoted.signal_id);
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
    } catch (err) {
      setPromoteNotice(
        err instanceof Error ? err.message : "Could not promote chunk.",
      );
    } finally {
      setPromotingChunkId(null);
    }
  };

  const handleRetryAi = async () => {
    if (!id || isRetryingAi) {
      return;
    }
    setActionError(null);
    setIsRetryingAi(true);
    try {
      const res = await retryClassification(id, getHeaders());
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
      if (res.state === "CLASSIFYING") {
        navigate(`/run/${id}`);
      }
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : "Failed to retry AI classification.",
      );
    } finally {
      setIsRetryingAi(false);
    }
  };

  const handleConfirmAndGenerate = async () => {
    if (!id || !run || isSubmittingAll) {
      return;
    }
    setActionError(null);
    setIsSubmittingAll(true);
    try {
      if (run.state !== "DECISIONS_SUBMITTED") {
        await submitDecisions(id);
        queryClient.setQueryData<RunDetail>(["run", id], (prev) =>
          prev ? { ...prev, state: "DECISIONS_SUBMITTED" } : prev,
        );
      }
      await synthesizeRun(id, getHeaders());
      setSubmitModalOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
      navigate(`/run/${id}/outputs`);
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : "Failed to submit or generate outputs.",
      );
    } finally {
      setIsSubmittingAll(false);
    }
  };

  const handleSynthesizeOnly = async () => {
    if (!id || isSubmittingAll) {
      return;
    }
    setActionError(null);
    setIsSubmittingAll(true);
    try {
      await synthesizeRun(id, getHeaders());
      void queryClient.invalidateQueries({ queryKey: ["run", id] });
      navigate(`/run/${id}/outputs`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to generate outputs.",
      );
    } finally {
      setIsSubmittingAll(false);
    }
  };

  const submitSummary = useMemo(() => {
    if (!run) {
      return {
        threats: 0,
        noise: 0,
        needsEvidence: 0,
        gutFinalChanged: 0,
      };
    }
    let threats = 0;
    let noise = 0;
    let needsEvidence = 0;
    let gutFinalChanged = 0;

    for (const sig of run.signals) {
      const dec = decisionMap.get(sig.signal_id);
      if (!dec?.verdict) {
        continue;
      }
      if (dec.verdict === "material_threat") {
        threats += 1;
      } else if (dec.verdict === "ignore_noise") {
        noise += 1;
      } else if (dec.verdict === "needs_more_evidence") {
        needsEvidence += 1;
      }

      if (!dec.gut_skipped && dec.gut_verdict) {
        const normalizedGut =
          GUT_TO_VERDICT[dec.gut_verdict.trim().toLowerCase()] ??
          dec.gut_verdict;
        if (normalizedGut !== dec.verdict) {
          gutFinalChanged += 1;
        }
      }
    }

    return { threats, noise, needsEvidence, gutFinalChanged };
  }, [decisionMap, run]);

  const activeSignalChunks = useMemo(() => {
    if (!run || !activeSignal) {
      return [];
    }
    const idSet = new Set(activeSignal.chunk_ids);
    return run.diff.chunks.filter((chunk) => idSet.has(chunk.chunk_id));
  }, [activeSignal, run]);

  const promoChunkIdSet = useMemo(
    () => new Set(run?.diff.promo_chunk_ids ?? []),
    [run?.diff.promo_chunk_ids],
  );

  const activeSignalHasPromo = useMemo(() => {
    if (!activeSignal || promoChunkIdSet.size === 0) {
      return false;
    }
    return activeSignal.chunk_ids.some((cid) => promoChunkIdSet.has(cid));
  }, [activeSignal, promoChunkIdSet]);

  const nonEnglishLangEntries = useMemo(
    () => Object.entries(run?.diff.non_english_langs ?? {}),
    [run?.diff.non_english_langs],
  );

  const showRedesignWarning = Boolean(
    run?.diff.redesign_warning ||
      (run?.diff.material_chunk_ids.length ?? 0) > 40,
  );

  const is404 = error instanceof ApiError && error.status === 404;

  return (
    <section aria-labelledby="gate-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h1
            id="gate-heading"
            className="text-2xl font-semibold tracking-tight text-slate-900"
          >
            Strategic Stance Gate
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Blind-first evidence check before AI reasoning, then a required
            verdict, stance, and one-sentence rationale.
          </p>
        </div>
        <span className="rounded-md border border-slate-200 bg-white px-2.5 py-1 font-mono text-xs text-slate-700">
          {`run ${id ?? ""}`}
        </span>
      </div>

      {is404 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Run not found or expired
          </h2>
          <p className="mt-1.5 text-sm text-slate-600">
            This run ID does not exist or has expired from ephemeral storage.
          </p>
          <div className="mt-4">
            <Link
              to="/"
              className="inline-flex items-center rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Back to Setup
            </Link>
          </div>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950"
        >
          <h2 className="text-sm font-semibold">Failed to load run</h2>
          <p className="mt-1 text-xs">{error.message}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void refetch()}
              className="rounded-lg border border-rose-400 bg-white px-3 py-1.5 text-xs font-semibold text-rose-900 hover:bg-rose-100"
            >
              Retry
            </button>
            <Link
              to="/"
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
            >
              Back to Setup
            </Link>
          </div>
        </div>
      ) : isLoading || !run ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Loading gate signals and diff chunks…
        </div>
      ) : (
        <>
          <Stepper state={run.state} activeScreen="gate" />

          {showRedesignWarning ? (
            <div
              role="status"
              className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
            >
              <h2 className="text-sm font-semibold">Redesign detected</h2>
              <p className="mt-1 text-xs leading-5">
                Redesign detected (&gt;40 material changes) — AI analyzed the
                top 24 chunks by materiality; remaining chunks appear under
                &apos;Not analyzed by AI&apos; for manual review.
              </p>
            </div>
          ) : null}

          {nonEnglishLangEntries.length > 0 ? (
            <div
              aria-label="Language detection notices"
              className="flex flex-wrap items-center gap-2"
            >
              {nonEnglishLangEntries.map(([pageUrl, lang]) => (
                <span
                  key={pageUrl}
                  title={pageUrl}
                  className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-950"
                >
                  {`Language: ${lang} — keyword detection limited`}
                </span>
              ))}
            </div>
          ) : null}

          {isLlmUnavailable ? (
            <div
              role="status"
              className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold">
                    AI unavailable — manual diff review
                  </h2>
                  <p className="mt-1 text-xs leading-5">
                    All free-tier AI providers are currently exhausted. You can
                    inspect every material diff chunk verbatim below, add a free
                    BYOK key, or retry AI classification.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={isRetryingAi}
                    onClick={() => void handleRetryAi()}
                    className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    {isRetryingAi ? "Retrying…" : "Retry AI classification"}
                  </button>
                  <ByokModal />
                </div>
              </div>
            </div>
          ) : null}

          {isDecisionsSubmitted ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-teal-300 bg-teal-50 p-4 text-teal-950">
              <div>
                <h2 className="text-sm font-semibold">
                  Decisions already submitted
                </h2>
                <p className="mt-0.5 text-xs">
                  All signals are locked and saved. Generate outputs now to
                  synthesize your battlecard and copy drafts.
                </p>
              </div>
              <button
                type="button"
                disabled={isSubmittingAll}
                onClick={() => void handleSynthesizeOnly()}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {isSubmittingAll ? "Generating…" : "Generate outputs now"}
              </button>
            </div>
          ) : isPostGateState ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 text-slate-900">
              <p className="text-xs font-medium text-slate-700">
                {`This run is in state ${run.state}. Gate decisions are read-only.`}
              </p>
              <Link
                to={`/run/${id}/outputs`}
                className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Go to Outputs →
              </Link>
            </div>
          ) : null}

          {actionError ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-900"
            >
              {actionError}
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Sidebar */}
            <aside
              aria-label="Signals and unanalyzed chunks"
              className="space-y-5 lg:col-span-4"
            >
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                  {`Signals (${decidedCount} of ${run.signals.length} decided)`}
                </h2>

                {run.signals.length === 0 ? (
                  <p className="mt-3 text-xs text-slate-600">
                    No AI-classified signals yet.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2">
                    {run.signals.map((signal) => (
                      <li key={signal.signal_id}>
                        <SignalCard
                          signal={signal}
                          decision={decisionMap.get(signal.signal_id)}
                          active={activeSignal?.signal_id === signal.signal_id}
                          onSelect={(sigId) => setSelectedSignalId(sigId)}
                        />
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {isLlmUnavailable && allMaterialChunks.length > 0 ? (
                <div className="rounded-xl border border-amber-300 bg-amber-50/70 p-4">
                  <h2 className="text-xs font-semibold uppercase tracking-wide text-amber-950">
                    {`Material chunks (manual review) (${allMaterialChunks.length})`}
                  </h2>
                  <ul className="mt-3 space-y-2">
                    {allMaterialChunks.map((chunk) => {
                      const isSelected =
                        activeManualChunk?.chunk_id === chunk.chunk_id;
                      return (
                        <li key={chunk.chunk_id}>
                          <button
                            type="button"
                            onClick={() =>
                              setSelectedManualChunkId(chunk.chunk_id)
                            }
                            aria-current={isSelected ? "true" : undefined}
                            className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                              isSelected
                                ? "border-slate-900 bg-slate-900 text-white"
                                : "border-amber-200 bg-white text-slate-900 hover:bg-amber-50"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                              <span>{chunk.chunk_id}</span>
                              <span>{`Score ${chunk.score.toFixed(2)}`}</span>
                            </div>
                            <p className="mt-1 truncate font-medium">
                              {chunk.section_label}
                            </p>
                            {promoChunkIdSet.has(chunk.chunk_id) ? (
                              <span
                                className={`mt-1.5 inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                                  isSelected
                                    ? "border-amber-300/70 bg-amber-900/50 text-amber-100"
                                    : "border-amber-300 bg-amber-50 text-amber-950"
                                }`}
                              >
                                Possible promo
                              </span>
                            ) : null}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}

              {unclaimedMaterialChunks.length > 0 ? (
                <div className="rounded-xl border border-slate-200 bg-white p-4">
                  <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                    {`Not analyzed by AI (${unclaimedMaterialChunks.length})`}
                  </h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Material diff chunks outside AI signals can be promoted into
                    manual founder signals.
                  </p>
                  {promoteNotice ? (
                    <p
                      role="alert"
                      className="mt-2 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-2 text-xs text-amber-950"
                    >
                      {promoteNotice}
                    </p>
                  ) : null}
                  <ul className="mt-3 space-y-2.5">
                    {unclaimedMaterialChunks.map((chunk) => (
                      <li
                        key={chunk.chunk_id}
                        className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-slate-700">
                            {chunk.chunk_id}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {promoChunkIdSet.has(chunk.chunk_id) ? (
                              <span className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-950">
                                Possible promo
                              </span>
                            ) : null}
                            <span className="tabular-nums text-[11px] text-slate-600">
                              {`${chunk.op} · ${chunk.score.toFixed(2)}`}
                            </span>
                          </div>
                        </div>
                        <p className="mt-1 font-medium text-slate-900">
                          {chunk.section_label}
                        </p>
                        <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">
                          {chunk.after_text || chunk.before_text}
                        </p>
                        <button
                          type="button"
                          disabled={promotingChunkId === chunk.chunk_id}
                          onClick={() => void handlePromoteChunk(chunk.chunk_id)}
                          className="mt-2 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                        >
                          {promotingChunkId === chunk.chunk_id
                            ? "Promoting…"
                            : "Promote to manual signal"}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </aside>

            {/* Main Gate Workspace */}
            <div className="space-y-5 lg:col-span-8">
              {!activeSignal ? (
                isLlmUnavailable && activeManualChunk ? (
                  <div className="space-y-4">
                    <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                          STEP A · Evidence first (manual diff inspection)
                        </h2>
                        <div className="flex flex-wrap items-center gap-2">
                          {promoChunkIdSet.has(activeManualChunk.chunk_id) ? (
                            <span className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-950">
                              Possible promo
                            </span>
                          ) : null}
                          <span className="font-mono text-xs text-slate-600">
                            {activeManualChunk.chunk_id}
                          </span>
                        </div>
                      </div>
                      <DiffView chunks={[activeManualChunk]} />
                    </div>
                    <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
                      <h2 className="font-semibold">
                        AI unavailable — manual diff review
                      </h2>
                      <p className="mt-1 text-xs leading-5">
                        Retry AI classification or add a free BYOK key above to
                        resume automated signal classification and unlock gate
                        decisions.
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
                    No signals available to review in this run.
                  </div>
                )
              ) : (
                <>
                  {/* Step A */}
                  <section
                    aria-label="Step A: Evidence first"
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
                      <div>
                        <div className="text-xs font-bold uppercase tracking-wider text-teal-800">
                          STEP A · Evidence first (AI read hidden)
                        </div>
                        <h2 className="mt-1 text-base font-semibold text-slate-900">
                          {activeSignal.llm.headline?.trim() ||
                            activeSignal.section_label ||
                            activeSignal.signal_id}
                        </h2>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {activeSignalHasPromo ? (
                          <span className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-950">
                            Possible promo
                          </span>
                        ) : null}
                        <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-xs font-semibold text-slate-700">
                          {activeSignal.signal_id}
                        </span>
                      </div>
                    </div>

                    <div className="mt-4">
                      <DiffView
                        chunks={activeSignalChunks}
                        beforeQuote={activeSignal.llm.before_quote}
                        afterQuote={activeSignal.llm.after_quote}
                        sourceUrl={activeSignal.source_url}
                        sectionLabel={activeSignal.section_label}
                      />
                    </div>

                    <div className="mt-4 border-t border-slate-200 pt-4">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-slate-800">
                            Your gut read:
                          </span>
                          <button
                            type="button"
                            disabled={isGutLocked}
                            aria-pressed={effectiveGutVerdict === "threat"}
                            onClick={() =>
                              void handleRecordGut({
                                gut_verdict: "threat",
                                gut_skipped: false,
                              })
                            }
                            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                              effectiveGutVerdict === "threat"
                                ? "border-rose-700 bg-rose-700 text-white"
                                : "border-slate-300 bg-white text-slate-900 hover:bg-slate-50"
                            }`}
                          >
                            Threat (1)
                          </button>

                          <button
                            type="button"
                            disabled={isGutLocked}
                            aria-pressed={effectiveGutVerdict === "noise"}
                            onClick={() =>
                              void handleRecordGut({
                                gut_verdict: "noise",
                                gut_skipped: false,
                              })
                            }
                            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                              effectiveGutVerdict === "noise"
                                ? "border-slate-900 bg-slate-900 text-white"
                                : "border-slate-300 bg-white text-slate-900 hover:bg-slate-50"
                            }`}
                          >
                            Noise (2)
                          </button>

                          <button
                            type="button"
                            disabled={isGutLocked}
                            aria-pressed={effectiveGutVerdict === "unsure"}
                            onClick={() =>
                              void handleRecordGut({
                                gut_verdict: "unsure",
                                gut_skipped: false,
                              })
                            }
                            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                              effectiveGutVerdict === "unsure"
                                ? "border-amber-700 bg-amber-700 text-white"
                                : "border-slate-300 bg-white text-slate-900 hover:bg-slate-50"
                            }`}
                          >
                            Unsure (3)
                          </button>
                        </div>

                        <button
                          type="button"
                          disabled={isGutLocked}
                          onClick={() =>
                            void handleRecordGut({
                              gut_verdict: null,
                              gut_skipped: true,
                            })
                          }
                          className="text-xs font-medium text-slate-600 underline decoration-slate-300 underline-offset-2 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Skip blind step
                        </button>
                      </div>

                      {isStepAResolved ? (
                        <p className="mt-2.5 text-xs text-slate-600">
                          <span className="font-semibold text-slate-800">
                            Recorded gut:{" "}
                          </span>
                          {formatGutLabel(
                            effectiveGutVerdict,
                            effectiveGutSkipped,
                          ) || "Recorded"}
                          {activeDecision?.decided_at
                            ? " · Locked after final decision"
                            : ""}
                        </p>
                      ) : (
                        <p className="mt-2.5 text-xs text-slate-600">
                          Record your blind gut verdict (keys 1 / 2 / 3) or skip
                          to reveal the AI read and counter-interpretation.
                        </p>
                      )}

                      {gutError ? (
                        <p
                          role="alert"
                          className="mt-2 text-xs font-medium text-rose-700"
                        >
                          {gutError}
                        </p>
                      ) : null}
                    </div>
                  </section>

                  {/* Step B & Step C — strictly NOT rendered until Step A is resolved */}
                  {isStepAResolved ? (
                    <>
                      <section
                        aria-label="Step B: AI read and counter-interpretation"
                        className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
                      >
                        <div className="text-xs font-bold uppercase tracking-wider text-slate-700">
                          STEP B · AI read (revealed after Step A)
                        </div>

                        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                          {/* CounterInterpretation is FIRST in DOM so <768px stacks it ABOVE AI claim; md:order-2 puts it on the right on >=768px */}
                          <CounterInterpretation
                            counter={
                              activeSignal.founder_created || isLlmUnavailable
                                ? null
                                : activeSignal.llm.counter_interpretation
                            }
                            emptyMessage={
                              isLlmUnavailable
                                ? "AI unavailable — manual diff review."
                                : activeSignal.founder_created
                                  ? "Manual signal — no AI counter-interpretation."
                                  : undefined
                            }
                            className="md:order-2"
                          />

                          {/* AI claim card is SECOND in DOM with md:order-1 for >=768px left column */}
                          <article
                            aria-label="What the AI thinks"
                            className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-slate-900 md:order-1"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h3 className="text-sm font-semibold text-slate-900">
                                What the AI thinks
                              </h3>
                              <ProviderBadge
                                provider={activeSignal.provider}
                                model={activeSignal.model}
                                replayed={activeSignal.replayed}
                                founderCreated={activeSignal.founder_created}
                              />
                            </div>

                            {isLlmUnavailable ? (
                              <p className="mt-3 text-sm leading-6 text-slate-700">
                                AI unavailable — manual diff review.
                              </p>
                            ) : activeSignal.founder_created ? (
                              <div className="mt-3 space-y-2.5">
                                <p className="text-sm leading-6 text-slate-700">
                                  Manual signal — no AI commentary.
                                </p>
                                <EvidenceBadge
                                  status={
                                    activeSignal.before_verification ===
                                      "unverified" ||
                                    activeSignal.after_verification ===
                                      "unverified"
                                      ? "unverified"
                                      : activeSignal.after_verification !==
                                          "empty_ok"
                                        ? activeSignal.after_verification
                                        : activeSignal.before_verification
                                  }
                                  label={activeSignal.evidence_label}
                                  strength={activeSignal.evidence_strength}
                                />
                              </div>
                            ) : (
                              <div className="mt-3 space-y-3">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  {activeSignal.llm.change_type ? (
                                    <span className="inline-flex items-center rounded-full border border-slate-300 bg-white px-2.5 py-0.5 text-xs font-semibold text-slate-800">
                                      {humanizeEnum(
                                        activeSignal.llm.change_type,
                                      )}
                                    </span>
                                  ) : null}
                                  {activeSignal.llm.severity_estimate ? (
                                    <span className="inline-flex items-center rounded-full border border-slate-300 bg-white px-2.5 py-0.5 text-xs font-semibold uppercase text-slate-800">
                                      {activeSignal.llm.severity_estimate}
                                    </span>
                                  ) : null}
                                </div>

                                <EvidenceBadge
                                  status={
                                    activeSignal.before_verification ===
                                      "unverified" ||
                                    activeSignal.after_verification ===
                                      "unverified"
                                      ? "unverified"
                                      : activeSignal.after_verification !==
                                          "empty_ok"
                                        ? activeSignal.after_verification
                                        : activeSignal.before_verification
                                  }
                                  label={activeSignal.evidence_label}
                                  strength={activeSignal.evidence_strength}
                                  overconfident={activeSignal.overconfident}
                                  confidenceScore={
                                    activeSignal.llm.confidence_score
                                  }
                                />

                                <p className="whitespace-pre-wrap text-sm leading-6 text-slate-800">
                                  {activeSignal.llm.reasoning ||
                                    "No AI reasoning provided."}
                                </p>
                              </div>
                            )}
                          </article>
                        </div>
                      </section>

                      {/* Step C */}
                      <section
                        aria-label="Step C: Your call"
                        className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
                      >
                        <div className="border-b border-slate-200 pb-2.5 text-xs font-bold uppercase tracking-wider text-slate-700">
                          STEP C · Your call
                        </div>

                        {!activeSignal.grounded ? (
                          <div className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-rose-950">
                            <p className="text-xs font-semibold">
                              Unverified quote — deterministic verifier could
                              not match this quote verbatim in the diff.
                            </p>
                            <label className="mt-2 flex cursor-pointer items-center gap-2 text-xs font-medium">
                              <input
                                type="checkbox"
                                disabled={!isEditable}
                                checked={currentForm.manuallyVerifiedQuote}
                                onChange={(e) => {
                                  const checked = e.target.checked;
                                  updateCurrentForm({
                                    manuallyVerifiedQuote: checked,
                                    verdict:
                                      !checked &&
                                      currentForm.verdict === "material_threat"
                                        ? null
                                        : currentForm.verdict,
                                    stance:
                                      !checked &&
                                      currentForm.verdict === "material_threat"
                                        ? null
                                        : currentForm.stance,
                                  });
                                }}
                                className="h-4 w-4 rounded border-rose-400 text-slate-900 focus:ring-slate-900"
                              />
                              <span>
                                I checked the diff myself and this change is
                                real.
                              </span>
                            </label>
                          </div>
                        ) : null}

                        <div className="space-y-2">
                          <span
                            id="gate-verdict-label"
                            className="block text-xs font-semibold uppercase tracking-wide text-slate-800"
                          >
                            Final verdict (required)
                          </span>
                          <RadioGroup.Root
                            value={currentForm.verdict ?? ""}
                            disabled={!isEditable}
                            onValueChange={(val) => {
                              const nextVerdict = val as Verdict;
                              setVerdictError(null);
                              setStanceError(null);
                              updateCurrentForm({
                                verdict: nextVerdict,
                                stance:
                                  nextVerdict === "material_threat"
                                    ? currentForm.stance
                                    : null,
                              });
                            }}
                            aria-labelledby="gate-verdict-label"
                            className="grid grid-cols-1 gap-2 sm:grid-cols-3"
                          >
                            {VERDICT_OPTIONS.map((opt) => {
                              const isMaterialDisabled =
                                opt.value === "material_threat" &&
                                !activeSignal.grounded &&
                                !currentForm.manuallyVerifiedQuote;
                              const isOptionDisabled =
                                !isEditable || isMaterialDisabled;
                              const isSelected =
                                currentForm.verdict === opt.value;
                              const radioId = `verdict-option-${opt.value}`;

                              return (
                                <label
                                  key={opt.value}
                                  htmlFor={radioId}
                                  className={`flex items-start gap-2.5 rounded-lg border p-3 text-xs transition-colors ${
                                    isOptionDisabled
                                      ? "cursor-not-allowed bg-slate-100 opacity-55"
                                      : "cursor-pointer"
                                  } ${
                                    isSelected
                                      ? "border-slate-900 bg-slate-900/5 text-slate-950"
                                      : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
                                  }`}
                                >
                                  <RadioGroup.Item
                                    id={radioId}
                                    value={opt.value}
                                    disabled={isOptionDisabled}
                                    className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-slate-400 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900 focus:ring-offset-1 disabled:cursor-not-allowed data-[state=checked]:border-slate-900"
                                  >
                                    <RadioGroup.Indicator className="h-2 w-2 rounded-full bg-slate-900" />
                                  </RadioGroup.Item>
                                  <div>
                                    <div className="font-semibold text-slate-900">
                                      {opt.label}
                                    </div>
                                    <div className="mt-0.5 text-[11px] leading-4 text-slate-600">
                                      {opt.description}
                                    </div>
                                  </div>
                                </label>
                              );
                            })}
                          </RadioGroup.Root>
                          {verdictError ? (
                            <p
                              role="alert"
                              className="text-xs font-medium text-rose-700"
                            >
                              {verdictError}
                            </p>
                          ) : null}
                        </div>

                        {currentForm.verdict === "material_threat" ? (
                          <StanceSelector
                            value={currentForm.stance}
                            disabled={!isEditable}
                            error={stanceError}
                            onChange={(nextStance) => {
                              setStanceError(null);
                              updateCurrentForm({ stance: nextStance });
                            }}
                          />
                        ) : null}

                        <RationaleInput
                          value={currentForm.rationale}
                          aiText={activeAiText}
                          founderCreated={activeSignal.founder_created}
                          disabled={!isEditable}
                          showValidation={attemptedSave}
                          serverError={saveError}
                          onChange={(nextRationale) => {
                            if (saveError) {
                              setSaveError(null);
                            }
                            updateCurrentForm({ rationale: nextRationale });
                          }}
                        />

                        <div className="border-t border-slate-200 pt-3">
                          <button
                            type="button"
                            aria-expanded={overrideOpen}
                            onClick={() => setOverrideOpen((prev) => !prev)}
                            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700 hover:text-slate-950"
                          >
                            <span aria-hidden="true">
                              {overrideOpen ? "▾" : "▸"}
                            </span>
                            <span>Challenge AI labels (override)</span>
                          </button>

                          {overrideOpen ? (
                            <div className="mt-3 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-2">
                              <div>
                                <label
                                  htmlFor="override-change-type"
                                  className="block text-xs font-semibold text-slate-800"
                                >
                                  Override change type
                                </label>
                                <select
                                  id="override-change-type"
                                  disabled={!isEditable}
                                  value={currentForm.overrideChangeType}
                                  onChange={(e) =>
                                    updateCurrentForm({
                                      overrideChangeType: e.target.value as
                                        | ChangeType
                                        | "",
                                    })
                                  }
                                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                                >
                                  <option value="">Keep AI label</option>
                                  {ChangeTypeSchema.options.map((ct) => (
                                    <option key={ct} value={ct}>
                                      {humanizeEnum(ct)}
                                    </option>
                                  ))}
                                </select>
                              </div>

                              <div>
                                <label
                                  htmlFor="override-severity"
                                  className="block text-xs font-semibold text-slate-800"
                                >
                                  Override severity
                                </label>
                                <select
                                  id="override-severity"
                                  disabled={!isEditable}
                                  value={currentForm.overrideSeverity}
                                  onChange={(e) =>
                                    updateCurrentForm({
                                      overrideSeverity: e.target.value as
                                        | Severity
                                        | "",
                                    })
                                  }
                                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                                >
                                  <option value="">Keep AI label</option>
                                  {SeveritySchema.options.map((sev) => (
                                    <option key={sev} value={sev}>
                                      {humanizeEnum(sev)}
                                    </option>
                                  ))}
                                </select>
                              </div>
                            </div>
                          ) : null}
                        </div>

                        {isEditable ? (
                          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3">
                            <span className="text-[11px] text-slate-500">
                              Shortcut: Ctrl+Enter / Cmd+Enter
                            </span>
                            <button
                              type="button"
                              disabled={isSavingDecision}
                              onClick={() => void handleSaveDecision()}
                              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                            >
                              {isSavingDecision
                                ? "Saving…"
                                : "Save & next signal →"}
                            </button>
                          </div>
                        ) : null}
                      </section>
                    </>
                  ) : null}
                </>
              )}
            </div>
          </div>

          {/* Bottom Submit Bar (NO bulk Approve All button anywhere) */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3.5 shadow-sm">
            <div className="text-xs text-slate-700">
              {run.signals.length > 0 ? (
                <span>
                  <span className="font-semibold text-slate-900">
                    {`${decidedCount} of ${run.signals.length} signals decided`}
                  </span>
                  {decidedCount < run.signals.length
                    ? " — decide every signal individually to unlock synthesis."
                    : " — ready to submit decisions."}
                </span>
              ) : (
                <span>0 signals in gate.</span>
              )}
            </div>

            {isDecisionsSubmitted ? (
              <button
                type="button"
                disabled={isSubmittingAll}
                onClick={() => void handleSynthesizeOnly()}
                className="rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
              >
                {isSubmittingAll ? "Generating…" : "Generate outputs now"}
              </button>
            ) : (
              <button
                type="button"
                disabled={
                  !isEditable ||
                  run.signals.length === 0 ||
                  decidedCount < run.signals.length
                }
                onClick={() => {
                  setActionError(null);
                  setSubmitModalOpen(true);
                }}
                className="rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Submit all decisions
              </button>
            )}
          </div>

          {/* Submit Confirmation Modal */}
          <Dialog.Root
            open={submitModalOpen}
            onOpenChange={(nextOpen) => {
              if (!isSubmittingAll) {
                setSubmitModalOpen(nextOpen);
              }
            }}
          >
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[1px]" />
              <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl focus:outline-none">
                <Dialog.Title className="text-base font-semibold text-slate-900">
                  Submit all decisions
                </Dialog.Title>
                <Dialog.Description className="mt-1.5 text-xs leading-5 text-slate-600">
                  Review your judgment summary before advancing to Call #2
                  synthesis.
                </Dialog.Description>

                <div className="mt-4 space-y-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs leading-5 text-slate-800">
                  <p className="font-medium text-slate-900">
                    {`You marked ${submitSummary.threats} Material ${submitSummary.threats === 1 ? "Threat" : "Threats"}, ${submitSummary.noise} Noise, ${submitSummary.needsEvidence} Needs More Evidence.`}
                  </p>
                  <p>
                    {`Your final verdict differed from your gut on ${submitSummary.gutFinalChanged} ${submitSummary.gutFinalChanged === 1 ? "signal" : "signals"}.`}
                  </p>
                  <p className="font-medium text-teal-900">
                    {submitSummary.threats > 0
                      ? `Only the ${submitSummary.threats} ${submitSummary.threats === 1 ? "threat" : "threats"} will be used to draft outputs.`
                      : "No outputs will be drafted; run will complete with no action."}
                  </p>
                </div>

                {actionError ? (
                  <p
                    role="alert"
                    className="mt-3 text-xs font-medium text-rose-700"
                  >
                    {actionError}
                  </p>
                ) : null}

                <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
                  <Dialog.Close asChild>
                    <button
                      type="button"
                      disabled={isSubmittingAll}
                      className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                    >
                      Go back
                    </button>
                  </Dialog.Close>
                  <button
                    type="button"
                    disabled={isSubmittingAll}
                    onClick={() => void handleConfirmAndGenerate()}
                    className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    {isSubmittingAll
                      ? "Submitting & generating…"
                      : "Confirm & generate"}
                  </button>
                </div>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </>
      )}
    </section>
  );
}
