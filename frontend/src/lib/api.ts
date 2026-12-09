import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import type { z } from "zod";
import {
  AuditLogSchema,
  CreateRunResponseSchema,
  DecisionSchema,
  DemoScenariosResponseSchema,
  DraftReviewResponseSchema,
  GutVerdictResponseSchema,
  HealthzSchema,
  ReadyzSchema,
  RetryClassificationResponseSchema,
  RunDetailSchema,
  SignalSchema,
  SubmitDecisionsResponseSchema,
  SynthesizeResponseSchema,
  type AuditLog,
  type CreateRunRequest,
  type CreateRunResponse,
  type Decision,
  type DemoScenariosResponse,
  type DraftReviewIn,
  type DraftReviewResponse,
  type GutVerdictIn,
  type GutVerdictResponse,
  type Healthz,
  type Readyz,
  type RetryClassificationResponse,
  type RunDetail,
  type RunState,
  type Signal,
  type SignalDecisionIn,
  type SubmitDecisionsResponse,
  type SynthesizeResponse,
} from "./schemas";

const viteEnv = (
  import.meta as unknown as { env?: Record<string, string | undefined> }
).env;

export const API_BASE_URL = (viteEnv?.VITE_API_BASE_URL ?? "").replace(
  /\/+$/,
  "",
);

function buildUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export interface ApiErrorOptions {
  status: number;
  message: string;
  code?: string;
  state?: string;
  allowed?: string[];
  action?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly state?: string;
  readonly allowed?: string[];
  readonly action?: string;

  constructor({ status, message, code, state, allowed, action }: ApiErrorOptions) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.state = state;
    this.allowed = allowed;
    this.action = action;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toStringArray(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) {
    return undefined;
  }
  const strings = value.filter((item): item is string => typeof item === "string");
  return strings.length > 0 || value.length === 0 ? strings : undefined;
}

function formatIllegalTransitionMessage(
  code: string,
  state?: string,
  allowed?: string[],
  action?: string,
): string {
  const actionPart = action ? `Action '${action}'` : "Action";
  const statePart = state ? ` in state '${state}'` : "";
  const allowedPart =
    allowed && allowed.length > 0 ? ` (allowed: ${allowed.join(", ")})` : "";
  return `${actionPart} not permitted${statePart}: ${code}${allowedPart}`;
}

export function normalizeErrorPayload(
  status: number,
  rawBody: string,
  statusText = "",
): ApiError {
  const trimmed = rawBody.trim();
  if (!trimmed) {
    return new ApiError({
      status,
      message: statusText ? `HTTP ${status} ${statusText}` : `HTTP ${status}`,
    });
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return new ApiError({
      status,
      message: trimmed,
    });
  }

  if (!isRecord(parsed)) {
    return new ApiError({
      status,
      message: typeof parsed === "string" ? parsed : trimmed,
    });
  }

  if ("detail" in parsed) {
    const detail = parsed.detail;
    if (typeof detail === "string" && detail.trim()) {
      return new ApiError({
        status,
        code: typeof parsed.error === "string" ? parsed.error : undefined,
        message: detail,
      });
    }
    if (isRecord(detail)) {
      const code =
        typeof detail.error === "string" ? detail.error : "request_error";
      const state =
        typeof detail.state === "string" ? detail.state : undefined;
      const allowed = toStringArray(detail.allowed);
      const action =
        typeof detail.action === "string" ? detail.action : undefined;
      const explicitMessage =
        typeof detail.message === "string" ? detail.message : undefined;
      return new ApiError({
        status,
        code,
        state,
        allowed,
        action,
        message:
          explicitMessage ??
          formatIllegalTransitionMessage(code, state, allowed, action),
      });
    }
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (!isRecord(item)) {
            return String(item);
          }
          const loc = Array.isArray(item.loc)
            ? item.loc
                .filter((seg) => seg !== "body")
                .map((seg) => String(seg))
                .join(".")
            : "";
          const msg =
            typeof item.msg === "string" ? item.msg : JSON.stringify(item);
          return loc ? `${loc}: ${msg}` : msg;
        })
        .filter(Boolean);
      return new ApiError({
        status,
        code: "validation_error",
        message: parts.length > 0 ? parts.join("; ") : `Validation failed (${status})`,
      });
    }
  }

  if (typeof parsed.error === "string") {
    const code = parsed.error;
    const state = typeof parsed.state === "string" ? parsed.state : undefined;
    const allowed = toStringArray(parsed.allowed);
    const action = typeof parsed.action === "string" ? parsed.action : undefined;
    const message =
      state !== undefined || allowed !== undefined
        ? formatIllegalTransitionMessage(code, state, allowed, action)
        : code;
    return new ApiError({
      status,
      code,
      state,
      allowed,
      action,
      message,
    });
  }

  return new ApiError({
    status,
    message: trimmed,
  });
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let text = "";
  try {
    text = await res.text();
  } catch {
    text = "";
  }
  return normalizeErrorPayload(res.status, text, res.statusText);
}

function buildRequestHeaders(
  byokHeaders?: Record<string, string>,
  hasJsonBody = false,
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (hasJsonBody) {
    headers["Content-Type"] = "application/json";
  }
  if (byokHeaders) {
    const provider = byokHeaders["X-RivalDiff-BYOK-Provider"]?.trim();
    const key = byokHeaders["X-RivalDiff-BYOK-Key"]?.trim();
    if (provider && key) {
      headers["X-RivalDiff-BYOK-Provider"] = provider;
      headers["X-RivalDiff-BYOK-Key"] = key;
    }
  }
  return headers;
}

function parseWithSchema<T>(
  schema: z.ZodType<T>,
  data: unknown,
  path: string,
): T {
  const result = schema.safeParse(data);
  if (!result.success) {
    const issues = result.error.issues
      .slice(0, 4)
      .map((issue) => `${issue.path.join(".") || "root"}: ${issue.message}`)
      .join("; ");
    throw new ApiError({
      status: 500,
      code: "response_schema_mismatch",
      message: `Unexpected response shape from ${path}: ${issues}`,
    });
  }
  return result.data;
}

async function requestJson<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const res = await fetch(buildUrl(path), init);
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  let rawJson: unknown;
  try {
    rawJson = await res.json();
  } catch {
    throw new ApiError({
      status: res.status,
      code: "invalid_json",
      message: `Invalid JSON response from ${path}`,
    });
  }
  return parseWithSchema(schema, rawJson, path);
}

const ACTIVE_RUN_STATES: ReadonlySet<RunState> = new Set([
  "CREATED",
  "INGESTING",
  "DIFFING",
  "CLASSIFYING",
  "SYNTHESIZING",
]);

export function isActiveRunState(state: RunState): boolean {
  return ACTIVE_RUN_STATES.has(state);
}

export async function fetchHealthz(): Promise<Healthz> {
  return requestJson("/healthz", HealthzSchema, { method: "GET" });
}

export async function fetchReadyz(): Promise<Readyz> {
  return requestJson("/readyz", ReadyzSchema, { method: "GET" });
}

export async function fetchDemoScenarios(): Promise<DemoScenariosResponse> {
  return requestJson("/api/demo/scenarios", DemoScenariosResponseSchema, {
    method: "GET",
  });
}

export async function createRun(
  payload: CreateRunRequest,
  byokHeaders?: Record<string, string>,
): Promise<CreateRunResponse> {
  return requestJson("/api/runs", CreateRunResponseSchema, {
    method: "POST",
    headers: buildRequestHeaders(byokHeaders, true),
    body: JSON.stringify(payload),
  });
}

export async function fetchRun(runId: string): Promise<RunDetail> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}`,
    RunDetailSchema,
    { method: "GET" },
  );
}

export async function deleteRun(runId: string): Promise<void> {
  const path = `/api/runs/${encodeURIComponent(runId)}`;
  const res = await fetch(buildUrl(path), { method: "DELETE" });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
}

export async function retryClassification(
  runId: string,
  byokHeaders?: Record<string, string>,
): Promise<RetryClassificationResponse> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/retry-classification`,
    RetryClassificationResponseSchema,
    {
      method: "POST",
      headers: buildRequestHeaders(byokHeaders, false),
    },
  );
}

export async function putGutVerdict(
  runId: string,
  signalId: string,
  payload: GutVerdictIn,
): Promise<GutVerdictResponse> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/signals/${encodeURIComponent(signalId)}/gut`,
    GutVerdictResponseSchema,
    {
      method: "PUT",
      headers: buildRequestHeaders(undefined, true),
      body: JSON.stringify(payload),
    },
  );
}

export async function putSignalDecision(
  runId: string,
  signalId: string,
  payload: SignalDecisionIn,
): Promise<Decision> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/signals/${encodeURIComponent(signalId)}/decision`,
    DecisionSchema,
    {
      method: "PUT",
      headers: buildRequestHeaders(undefined, true),
      body: JSON.stringify(payload),
    },
  );
}

export async function promoteChunk(
  runId: string,
  chunkId: string,
): Promise<Signal> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/chunks/${encodeURIComponent(chunkId)}/promote`,
    SignalSchema,
    { method: "POST" },
  );
}

export async function submitDecisions(
  runId: string,
): Promise<SubmitDecisionsResponse> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/decisions/submit`,
    SubmitDecisionsResponseSchema,
    { method: "POST" },
  );
}

export async function synthesizeRun(
  runId: string,
  byokHeaders?: Record<string, string>,
): Promise<SynthesizeResponse> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/synthesize`,
    SynthesizeResponseSchema,
    {
      method: "POST",
      headers: buildRequestHeaders(byokHeaders, false),
    },
  );
}

export async function reviewDraft(
  runId: string,
  draftId: string,
  payload: DraftReviewIn,
): Promise<DraftReviewResponse> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/drafts/${encodeURIComponent(draftId)}`,
    DraftReviewResponseSchema,
    {
      method: "PUT",
      headers: buildRequestHeaders(undefined, true),
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchAuditJson(runId: string): Promise<AuditLog> {
  return requestJson(
    `/api/runs/${encodeURIComponent(runId)}/audit.json`,
    AuditLogSchema,
    { method: "GET" },
  );
}

export async function fetchAuditTextExport(
  runId: string,
  kind: "audit.md" | "battlecard.md",
): Promise<string> {
  const path = `/api/runs/${encodeURIComponent(runId)}/${kind}`;
  const res = await fetch(buildUrl(path), { method: "GET" });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  return res.text();
}

export function useRunQuery(
  runId: string | undefined,
): UseQueryResult<RunDetail, ApiError> {
  return useQuery<RunDetail, ApiError>({
    queryKey: ["run", runId],
    queryFn: () => fetchRun(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const data = query.state.data;
      if (data && isActiveRunState(data.state)) {
        return 1000;
      }
      return false;
    },
    retry: (failureCount, error) => {
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
        return false;
      }
      return failureCount < 1;
    },
  });
}
