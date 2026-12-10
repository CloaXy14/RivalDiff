import { z } from "zod";

function countWordTokens(text: string): number {
  return (text.match(/[\p{L}\p{N}_]+/gu) ?? []).length;
}

export const GENERIC_RATIONALES: ReadonlySet<string> = new Set([
  "ok",
  "agree",
  "fine",
  "yes",
  "no",
  "makes sense",
  "looks good",
  "as suggested",
  "same as ai",
]);

export const RunStateSchema = z.enum([
  "CREATED",
  "INGESTING",
  "FAILED",
  "BASELINE_SAVED",
  "DIFFING",
  "NO_MATERIAL_CHANGE",
  "CLASSIFYING",
  "AWAITING_HUMAN_REVIEW",
  "LLM_UNAVAILABLE",
  "DECISIONS_SUBMITTED",
  "COMPLETED_NO_ACTION",
  "SYNTHESIZING",
  "AWAITING_DRAFT_REVIEW",
  "COMPLETED",
]);
export type RunState = z.infer<typeof RunStateSchema>;

export const ModeSchema = z.enum(["demo", "live", "replay"]);
export type RunMode = z.infer<typeof ModeSchema>;

export const BaselineSourceSchema = z.enum(["stored", "wayback", "pasted"]);
export type BaselineSource = z.infer<typeof BaselineSourceSchema>;

export const ByokProviderSchema = z.enum(["groq", "gemini", "openrouter"]);
export type ByokProvider = z.infer<typeof ByokProviderSchema>;

export const ChangeTypeSchema = z.enum([
  "pricing_shift",
  "icp_pivot",
  "feature_claim",
  "messaging_reframe",
  "packaging_change",
]);
export type ChangeType = z.infer<typeof ChangeTypeSchema>;

export const SeveritySchema = z.enum(["low", "medium", "high"]);
export type Severity = z.infer<typeof SeveritySchema>;

export const AltExplanationSchema = z.enum([
  "temporary_promotion",
  "ab_test",
  "regional_variation",
  "vanity_rewording",
  "beta_or_experiment",
  "different_icp",
  "error_or_typo",
  "other",
]);
export type AltExplanation = z.infer<typeof AltExplanationSchema>;

export const StanceSchema = z.enum([
  "ignore",
  "match",
  "counter_position",
  "double_down",
]);
export type Stance = z.infer<typeof StanceSchema>;

export const VerdictSchema = z.enum([
  "material_threat",
  "ignore_noise",
  "needs_more_evidence",
]);
export type Verdict = z.infer<typeof VerdictSchema>;

export const GutVerdictSchema = z.enum([
  "threat",
  "noise",
  "unsure",
  "material_threat",
  "ignore_noise",
  "needs_more_evidence",
]);
export type GutVerdict = z.infer<typeof GutVerdictSchema>;

export const VerificationStatusSchema = z.enum([
  "verified_exact",
  "verified_normalized",
  "empty_ok",
  "unverified",
]);
export type VerificationStatus = z.infer<typeof VerificationStatusSchema>;

export const EvidenceLabelSchema = z.enum(["strong", "moderate", "weak"]);
export type EvidenceLabel = z.infer<typeof EvidenceLabelSchema>;

export const CopyPlacementSchema = z.enum([
  "hero_headline",
  "hero_subheadline",
  "pricing_page",
  "comparison_page",
  "faq",
  "sales_email_snippet",
]);
export type CopyPlacement = z.infer<typeof CopyPlacementSchema>;

export const DraftFlagCodeSchema = z.enum([
  "unsupported_number",
  "comparative_claim",
  "unverifiable_superlative",
]);
export type DraftFlagCode = z.infer<typeof DraftFlagCodeSchema>;

export const DraftReviewStatusSchema = z.enum([
  "pending",
  "accepted",
  "edited",
  "rejected",
]);
export type DraftReviewStatus = z.infer<typeof DraftReviewStatusSchema>;

export const DraftGeneratorSchema = z.enum(["llm", "template_fallback"]);
export type DraftGenerator = z.infer<typeof DraftGeneratorSchema>;

export const TokensSourceSchema = z.enum(["provider", "estimated", "recorded"]);
export type TokensSource = z.infer<typeof TokensSourceSchema>;

export const AuditActorSchema = z.enum(["system", "llm", "founder"]);
export type AuditActor = z.infer<typeof AuditActorSchema>;

export const FounderPositioningSchema = z.object({
  product_name: z.string().min(1).max(120),
  positioning: z.string().min(10).max(600),
  icp: z.string().min(3).max(200),
  key_differentiator: z.string().min(3).max(200),
});
export type FounderPositioning = z.infer<typeof FounderPositioningSchema>;

export const DemoScenarioMetaSchema = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  competitor_name: z.string(),
  urls: z.array(z.string()),
});
export type DemoScenarioMeta = z.infer<typeof DemoScenarioMetaSchema>;

export const DemoScenariosResponseSchema = z.object({
  scenarios: z.array(DemoScenarioMetaSchema),
});
export type DemoScenariosResponse = z.infer<typeof DemoScenariosResponseSchema>;

export const HealthzSchema = z.object({
  status: z.literal("ok"),
  app_env: z.string(),
  git_sha: z.string(),
});
export type Healthz = z.infer<typeof HealthzSchema>;

export const ReadyzProviderSchema = z.object({
  id: z.string(),
  family: z.string(),
  model: z.string(),
  tier: z.string(),
  available: z.boolean(),
});
export type ReadyzProvider = z.infer<typeof ReadyzProviderSchema>;

export const ReadyzSchema = z.object({
  status: z.literal("ready"),
  providers: z.array(ReadyzProviderSchema),
  open_circuits: z.record(z.string(), z.number()),
  shared_quota_remaining: z.record(z.string(), z.number()),
});
export type Readyz = z.infer<typeof ReadyzSchema>;

export const SnapshotBlockSchema = z
  .object({
    block_id: z.string().optional(),
    kind: z.string().optional(),
    section_label: z.string().optional(),
    text: z.string().optional(),
    href_path: z.string().nullable().optional(),
  })
  .passthrough();
export type SnapshotBlock = z.infer<typeof SnapshotBlockSchema>;

export const SnapshotSchema = z.object({
  id: z.string(),
  url: z.string(),
  role: z.string(),
  source: z.string(),
  fetched_at: z.string().nullable(),
  http_status: z.number().int().nullable(),
  robots_allowed: z.boolean().nullable(),
  raw_sha256: z.string(),
  text_sha256: z.string(),
  blocks: z.array(SnapshotBlockSchema),
  pii_redactions: z.record(z.string(), z.number()),
});
export type Snapshot = z.infer<typeof SnapshotSchema>;

export const DiffChunkSchema = z.object({
  chunk_id: z.string(),
  url: z.string(),
  section_label: z.string(),
  kind: z.string(),
  op: z.string(),
  before_text: z.string(),
  after_text: z.string(),
  score: z.number(),
  numeric_delta: z.boolean(),
  keyword_delta: z.boolean(),
  keywords_added: z.array(z.string()),
  keywords_removed: z.array(z.string()),
  material: z.boolean(),
});
export type DiffChunk = z.infer<typeof DiffChunkSchema>;

export const NoiseReportSchema = z.object({
  suppressed_count: z.number().int(),
  by_rule: z.record(z.string(), z.number()),
});
export type NoiseReport = z.infer<typeof NoiseReportSchema>;

export const IngestErrorSchema = z.object({
  url: z.string(),
  code: z.string(),
  message: z.string(),
});
export type IngestError = z.infer<typeof IngestErrorSchema>;

export const DiffDetailSchema = z.object({
  raw_changed_blocks: z.number().int(),
  threshold: z.number(),
  short_circuit: z.boolean(),
  noise_report: NoiseReportSchema,
  chunks: z.array(DiffChunkSchema),
  material_chunk_ids: z.array(z.string()),
  uncovered_chunk_ids: z.array(z.string()),
  overflow_chunk_ids: z.array(z.string()),
  unclassified_chunk_ids: z.array(z.string()),
  redesign_warning: z.boolean().optional(),
  promo_chunk_ids: z.array(z.string()).optional(),
  snapshot_langs: z.record(z.string(), z.string()).optional(),
  non_english_langs: z.record(z.string(), z.string()).optional(),
  low_content_urls: z.array(z.string()).optional(),
  bot_wall_urls: z.array(z.string()).optional(),
  robots_blocked_urls: z.array(z.string()).optional(),
  ingest_errors: z.array(IngestErrorSchema).optional(),
});
export type DiffDetail = z.infer<typeof DiffDetailSchema>;

export const CounterInterpretationSchema = z.object({
  why_you_might_ignore_this: z.string().optional(),
  alternative_explanation: AltExplanationSchema.optional(),
  evidence_that_would_confirm: z.string().optional(),
});
export type CounterInterpretation = z.infer<typeof CounterInterpretationSchema>;

export const SignalLlmSchema = z.object({
  chunk_ids: z.array(z.string()).optional(),
  quote_chunk_id: z.string().optional(),
  change_type: ChangeTypeSchema.optional(),
  severity_estimate: SeveritySchema.optional(),
  headline: z.string().optional(),
  before_quote: z.string().optional(),
  after_quote: z.string().optional(),
  source_url: z.string().optional(),
  section_label: z.string().optional(),
  reasoning: z.string().optional(),
  confidence_score: z.number().min(0).max(1).optional(),
  counter_interpretation: CounterInterpretationSchema.optional(),
});
export type SignalLlm = z.infer<typeof SignalLlmSchema>;

export const SignalSchema = z.object({
  id: z.string().optional(),
  signal_id: z.string(),
  run_id: z.string().optional(),
  llm: SignalLlmSchema,
  source_url: z.string(),
  section_label: z.string(),
  before_verification: VerificationStatusSchema,
  after_verification: VerificationStatusSchema,
  grounded: z.boolean(),
  evidence_strength: z.number().min(0).max(1),
  evidence_label: EvidenceLabelSchema,
  overconfident: z.boolean(),
  provider: z.string(),
  model: z.string(),
  replayed: z.boolean(),
  founder_created: z.boolean(),
  chunk_ids: z.array(z.string()),
});
export type Signal = z.infer<typeof SignalSchema>;

export const DecisionSchema = z.object({
  run_id: z.string().optional(),
  signal_id: z.string(),
  gut_verdict: GutVerdictSchema.nullable(),
  gut_skipped: z.boolean(),
  gut_at: z.string().nullable(),
  verdict: VerdictSchema.nullable(),
  stance: StanceSchema.nullable(),
  rationale: z.string().nullable(),
  override_change_type: ChangeTypeSchema.nullable(),
  override_severity: SeveritySchema.nullable(),
  manually_verified_quote: z.boolean(),
  time_on_signal_ms: z.number().int(),
  decided_at: z.string().nullable(),
});
export type Decision = z.infer<typeof DecisionSchema>;

export const DraftFlagSchema = z.object({
  code: DraftFlagCodeSchema,
  detail: z.string(),
});
export type DraftFlag = z.infer<typeof DraftFlagSchema>;

export const VerifiedCitationSchema = z.object({
  before_quote: z.string(),
  after_quote: z.string(),
  source_url: z.string(),
  section_label: z.string(),
  before_verification: VerificationStatusSchema,
  after_verification: VerificationStatusSchema,
});
export type VerifiedCitation = z.infer<typeof VerifiedCitationSchema>;

export const BattlecardEntrySchema = z.object({
  signal_id: z.string(),
  competitor_move: z.string(),
  stance_applied: StanceSchema,
  talk_track: z.array(z.string()),
  likely_objection: z.string(),
  objection_response: z.string(),
  stance_risk: z.string(),
});
export type BattlecardEntry = z.infer<typeof BattlecardEntrySchema>;

export const BattlecardContentSchema = z.object({
  entry: BattlecardEntrySchema,
  verified_citation: VerifiedCitationSchema,
  founder_verdict: VerdictSchema,
  founder_stance: StanceSchema,
  founder_rationale: z.string(),
  flags: z.array(DraftFlagSchema),
  label: z.string(),
  review_status: DraftReviewStatusSchema,
  generator: DraftGeneratorSchema,
});
export type BattlecardContent = z.infer<typeof BattlecardContentSchema>;

export const CopySuggestionSchema = z.object({
  signal_id: z.string(),
  placement: CopyPlacementSchema,
  draft_text: z.string(),
  why_this_supports_stance: z.string(),
});
export type CopySuggestion = z.infer<typeof CopySuggestionSchema>;

export const CopyContentSchema = z.object({
  suggestion: CopySuggestionSchema,
  flags: z.array(DraftFlagSchema),
  label: z.string(),
  review_status: DraftReviewStatusSchema,
  generator: DraftGeneratorSchema,
});
export type CopyContent = z.infer<typeof CopyContentSchema>;

export const DraftSchema = z.object({
  id: z.string(),
  run_id: z.string().optional(),
  signal_id: z.string(),
  kind: z.enum(["battlecard", "copy"]),
  content: z.union([BattlecardContentSchema, CopyContentSchema]),
  flags: z.array(DraftFlagSchema),
  review_status: DraftReviewStatusSchema,
  edited_text: z.string().nullable(),
  reviewed_at: z.string().nullable(),
  generator: DraftGeneratorSchema,
});
export type Draft = z.infer<typeof DraftSchema>;

export const LLMCallSchema = z.object({
  call_no: z.number().int(),
  attempt: z.number().int(),
  provider: z.string(),
  model: z.string(),
  tier: z.string(),
  status: z.string(),
  http_status: z.number().int().nullable(),
  latency_ms: z.number().int(),
  prompt_tokens: z.number().int(),
  completion_tokens: z.number().int(),
  reasoning_tokens: z.number().int(),
  tokens_source: TokensSourceSchema,
  fallback_reason: z.string().nullable(),
  prompt_version: z.string(),
  prompt_sha256: z.string(),
  byok: z.boolean(),
  chaos_injected: z.boolean(),
  replayed: z.boolean(),
});
export type LLMCall = z.infer<typeof LLMCallSchema>;

export const FrugalitySchema = z.object({
  naive_tokens_clean: z.number().int(),
  naive_tokens_raw_html: z.number().int(),
  diff_prompt_tokens_est: z.number().int(),
  saved_pct_clean: z.number(),
  saved_pct_raw: z.number(),
});
export type Frugality = z.infer<typeof FrugalitySchema>;

export const TelemetrySchema = z.object({
  successful_calls: z.number().int(),
  total_attempts: z.number().int(),
  prompt_tokens: z.number().int(),
  completion_tokens: z.number().int(),
  reasoning_tokens: z.number().int(),
  cost_eur: z.number(),
});
export type Telemetry = z.infer<typeof TelemetrySchema>;

export const CognitiveMetricsSchema = z.object({
  signals_total: z.number().int(),
  gut_final_changed: z.number().int(),
  gut_skipped: z.number().int(),
  overrides: z.number().int(),
  unverified_overrides: z.number().int(),
  mean_time_per_signal_ms: z.number(),
  verdict_mix: z.record(z.string(), z.number()),
});
export type CognitiveMetrics = z.infer<typeof CognitiveMetricsSchema>;

export const AuditEventSchema = z.object({
  seq: z.number().int(),
  ts: z.string().nullable(),
  type: z.string(),
  actor: AuditActorSchema,
  payload: z.record(z.string(), z.unknown()),
  prev_hash: z.string(),
  hash: z.string(),
});
export type AuditEvent = z.infer<typeof AuditEventSchema>;

export const RunInputsSchema = z.object({
  positioning: FounderPositioningSchema.partial(),
  competitor_name: z.string(),
  urls: z.array(z.string()),
  baseline_source: z.string(),
  scenario_id: z.string().nullable(),
});
export type RunInputs = z.infer<typeof RunInputsSchema>;

export const RunDetailSchema = z.object({
  run_id: z.string(),
  mode: ModeSchema,
  scenario_id: z.string().nullable(),
  state: RunStateSchema,
  chaos_enabled: z.boolean(),
  error_message: z.string().nullable(),
  created_at: z.string().nullable(),
  updated_at: z.string().nullable(),
  expires_at: z.string().nullable(),
  inputs: RunInputsSchema,
  snapshots: z.array(SnapshotSchema),
  diff: DiffDetailSchema,
  signals: z.array(SignalSchema),
  decisions: z.array(DecisionSchema),
  drafts: z.array(DraftSchema),
  founder_to_confirm: z.array(z.string()),
  llm_calls: z.array(LLMCallSchema),
  frugality: FrugalitySchema,
  telemetry: TelemetrySchema,
  cognitive_metrics: CognitiveMetricsSchema,
  events: z.array(AuditEventSchema),
});
export type RunDetail = z.infer<typeof RunDetailSchema>;

export const PastedUrlSnapshotsSchema = z.object({
  t_minus_1: z.string().nullable().optional(),
  t0: z.string().nullable().optional(),
});
export type PastedUrlSnapshots = z.infer<typeof PastedUrlSnapshotsSchema>;

export const CreateRunRequestSchema = z.object({
  mode: ModeSchema.optional(),
  scenario_id: z.string().nullable().optional(),
  positioning: FounderPositioningSchema.nullable().optional(),
  competitor_name: z.string().nullable().optional(),
  urls: z.array(z.string()).max(3).optional(),
  baseline_source: BaselineSourceSchema.optional(),
  pasted: z.record(z.string(), PastedUrlSnapshotsSchema).optional(),
  chaos_enabled: z.boolean().optional(),
});
export type CreateRunRequest = z.infer<typeof CreateRunRequestSchema>;

export const CreateRunResponseSchema = z.object({
  run_id: z.string(),
  state: RunStateSchema,
});
export type CreateRunResponse = z.infer<typeof CreateRunResponseSchema>;

export const RetryClassificationResponseSchema = z.object({
  run_id: z.string(),
  state: RunStateSchema,
});
export type RetryClassificationResponse = z.infer<
  typeof RetryClassificationResponseSchema
>;

export const GutVerdictInSchema = z
  .object({
    gut_verdict: GutVerdictSchema.nullable().optional(),
    gut_skipped: z.boolean().optional(),
  })
  .superRefine((val, ctx) => {
    const skipped = val.gut_skipped ?? false;
    if (!skipped && (val.gut_verdict === undefined || val.gut_verdict === null)) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["gut_verdict"],
        message: "gut_verdict is required unless gut_skipped is true",
      });
    }
  });
export type GutVerdictIn = z.infer<typeof GutVerdictInSchema>;

export const GutVerdictResponseSchema = z.object({
  run_id: z.string(),
  signal_id: z.string(),
  gut_verdict: GutVerdictSchema.nullable(),
  gut_skipped: z.boolean(),
  gut_at: z.string().nullable(),
});
export type GutVerdictResponse = z.infer<typeof GutVerdictResponseSchema>;

export const SignalDecisionInSchema = z
  .object({
    verdict: VerdictSchema,
    stance: StanceSchema.nullable(),
    rationale: z.string(),
    override_change_type: ChangeTypeSchema.nullable().optional(),
    override_severity: SeveritySchema.nullable().optional(),
    manually_verified_quote: z.boolean().optional(),
    time_on_signal_ms: z.number().int().min(0),
  })
  .superRefine((val, ctx) => {
    if (val.verdict === "material_threat" && val.stance === null) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["stance"],
        message: "A stance is required for a Material Threat",
      });
    }
    if (val.verdict !== "material_threat" && val.stance !== null) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["stance"],
        message: "A stance is only allowed for a Material Threat",
      });
    }
    if (val.rationale.length < 20) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["rationale"],
        message:
          "Explain your reasoning in one real sentence (5+ words, 20–280 characters).",
      });
    } else if (val.rationale.length > 280) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["rationale"],
        message: "Keep rationale within 280 characters.",
      });
    } else if (
      countWordTokens(val.rationale) < 5 ||
      GENERIC_RATIONALES.has(val.rationale.trim().toLowerCase())
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["rationale"],
        message:
          "Explain your reasoning in one real sentence (5+ words, 20–280 characters).",
      });
    }
  });
export type SignalDecisionIn = z.infer<typeof SignalDecisionInSchema>;

export const SubmitDecisionsResponseSchema = z.object({
  run_id: z.string(),
  state: RunStateSchema,
  decided: z.number().int(),
});
export type SubmitDecisionsResponse = z.infer<typeof SubmitDecisionsResponseSchema>;

export const SynthesizeResponseSchema = z.object({
  run_id: z.string(),
  state: RunStateSchema,
  drafts_count: z.number().int(),
});
export type SynthesizeResponse = z.infer<typeof SynthesizeResponseSchema>;

export const DraftReviewInSchema = z
  .object({
    review_status: z.enum(["accepted", "edited", "rejected"]),
    edited_text: z.string().nullable().optional(),
  })
  .superRefine((val, ctx) => {
    if (
      val.review_status === "edited" &&
      (!val.edited_text || val.edited_text.trim().length === 0)
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["edited_text"],
        message: "edited_text is required and must be non-empty when editing a draft",
      });
    }
  });
export type DraftReviewIn = z.infer<typeof DraftReviewInSchema>;

export const DraftReviewResponseSchema = z.object({
  draft: DraftSchema,
  run_state: RunStateSchema,
  pending_drafts: z.number().int(),
});
export type DraftReviewResponse = z.infer<typeof DraftReviewResponseSchema>;

export const AuditOutputsSchema = z
  .object({
    battlecard: z.array(z.record(z.string(), z.unknown())),
    copy_suggestions: z.array(z.record(z.string(), z.unknown())),
    founder_to_confirm: z.array(z.string()),
  })
  .passthrough();
export type AuditOutputs = z.infer<typeof AuditOutputsSchema>;

export const AuditLlmUsageSchema = z.object({
  calls: z.array(LLMCallSchema),
  totals: z.object({
    successful_calls: z.number().int(),
    total_attempts: z.number().int(),
    prompt_tokens: z.number().int(),
    completion_tokens: z.number().int(),
    reasoning_tokens: z.number().int(),
  }),
  cost_eur: z.number(),
});
export type AuditLlmUsage = z.infer<typeof AuditLlmUsageSchema>;

export const AuditLogSchema = z.object({
  schema_version: z.literal("1.0"),
  run_id: z.string(),
  app_version: z.string(),
  git_sha: z.string(),
  mode: ModeSchema,
  state_at_export: z.string(),
  created_at: z.string(),
  exported_at: z.string(),
  inputs: RunInputsSchema,
  snapshots: z.array(SnapshotSchema),
  diff: z
    .object({
      raw_changed_blocks: z.number().int(),
      noise_report: NoiseReportSchema,
      threshold: z.number(),
      material_chunks: z.array(DiffChunkSchema),
      short_circuit: z.boolean(),
    })
    .passthrough(),
  ai_findings: z.array(SignalSchema),
  human_decisions: z.array(
    DecisionSchema.extend({
      overrides: z
        .object({
          change_type: ChangeTypeSchema.nullable(),
          severity: SeveritySchema.nullable(),
        })
        .optional(),
    }),
  ),
  outputs: AuditOutputsSchema.nullable(),
  llm_usage: AuditLlmUsageSchema,
  frugality: FrugalitySchema,
  cognitive_metrics: CognitiveMetricsSchema,
  events: z.array(AuditEventSchema),
  chain_head: z.string(),
});
export type AuditLog = z.infer<typeof AuditLogSchema>;
