const ENUM_OVERRIDES: Record<string, string> = {
  ab_test: "A/B test",
  icp_pivot: "ICP pivot",
  pricing_shift: "Pricing shift",
  feature_claim: "Feature claim",
  messaging_reframe: "Messaging reframe",
  packaging_change: "Packaging change",
  temporary_promotion: "Temporary promotion",
  regional_variation: "Regional variation",
  vanity_rewording: "Vanity rewording",
  beta_or_experiment: "Beta or experiment",
  different_icp: "Different ICP",
  error_or_typo: "Error or typo",
  material_threat: "Material threat",
  ignore_noise: "Ignore / noise",
  needs_more_evidence: "Needs more evidence",
  counter_position: "Counter-position",
  double_down: "Double down on differentiator",
  hero_headline: "Hero headline",
  hero_subheadline: "Hero subheadline",
  pricing_page: "Pricing page",
  comparison_page: "Comparison page",
  faq: "FAQ",
  sales_email_snippet: "Sales email snippet",
  template_fallback: "Template fallback",
  unsupported_number: "Unsupported number",
  comparative_claim: "Comparative claim",
  unverifiable_superlative: "Unverifiable superlative",
};

export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) {
    return "0";
  }
  return new Intl.NumberFormat("en-US").format(n);
}

export function formatTokens(n: number, estimated = false): string {
  const safe = Number.isFinite(n) ? Math.max(0, Math.round(n)) : 0;
  const prefix = estimated ? "~" : "";
  if (safe >= 1000) {
    const compact = (safe / 1000).toFixed(1).replace(/\.0$/, "");
    return `${prefix}${compact}k`;
  }
  return `${prefix}${formatNumber(safe)}`;
}

export function formatPercent(ratio01: number): string {
  if (!Number.isFinite(ratio01)) {
    return "0%";
  }
  const pct = Math.round(ratio01 * 100);
  return `${pct}%`;
}

export function formatEur(amount: number): string {
  const safe = Number.isFinite(amount) ? amount : 0;
  return `€${safe.toFixed(2)}`;
}

export function formatDurationMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) {
    return "0 ms";
  }
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  if (ms < 60_000) {
    return `${(ms / 1000).toFixed(1)} s`;
  }
  const mins = Math.floor(ms / 60_000);
  const secs = Math.round((ms % 60_000) / 1000);
  return `${mins}m ${secs}s`;
}

export function formatRelativeOrIso(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) {
    return iso;
  }
  const diffMs = Date.now() - parsed;
  if (diffMs >= 0 && diffMs < 60_000) {
    return "just now";
  }
  if (diffMs >= 60_000 && diffMs < 3_600_000) {
    return `${Math.floor(diffMs / 60_000)}m ago`;
  }
  if (diffMs >= 3_600_000 && diffMs < 86_400_000) {
    return `${Math.floor(diffMs / 3_600_000)}h ago`;
  }
  if (diffMs >= 86_400_000 && diffMs < 7 * 86_400_000) {
    return `${Math.floor(diffMs / 86_400_000)}d ago`;
  }
  return new Date(parsed).toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function truncateHash(hash: string, prefixLen = 4, suffixLen = 3): string {
  if (!hash) {
    return "";
  }
  if (hash.length <= prefixLen + suffixLen + 1) {
    return hash;
  }
  return `${hash.slice(0, prefixLen)}…${hash.slice(hash.length - suffixLen)}`;
}

export function humanizeEnum(value: string): string {
  if (!value) {
    return "";
  }
  const normalized = value.trim().toLowerCase();
  if (normalized in ENUM_OVERRIDES) {
    return ENUM_OVERRIDES[normalized];
  }
  const words = value.replace(/_/g, " ").trim().split(/\s+/);
  return words
    .map((word, index) => {
      if (index === 0) {
        return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
      }
      return word.toLowerCase();
    })
    .join(" ");
}

export function countWords(text: string): number {
  if (!text) {
    return 0;
  }
  const matches = text.match(/[\p{L}\p{N}_]+/gu);
  return matches ? matches.length : 0;
}

function lcsLength(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  if (m === 0 || n === 0) {
    return 0;
  }
  let prev = new Uint16Array(n + 1);
  let curr = new Uint16Array(n + 1);
  for (let i = 1; i <= m; i += 1) {
    const chA = a.charCodeAt(i - 1);
    for (let j = 1; j <= n; j += 1) {
      if (chA === b.charCodeAt(j - 1)) {
        curr[j] = prev[j - 1] + 1;
      } else {
        curr[j] = prev[j] >= curr[j - 1] ? prev[j] : curr[j - 1];
      }
    }
    const tmp = prev;
    prev = curr;
    curr = tmp;
    curr.fill(0);
  }
  return prev[n];
}

function indelRatioPercent(a: string, b: string): number {
  const total = a.length + b.length;
  if (total === 0) {
    return 100;
  }
  const lcs = lcsLength(a, b);
  return Math.round(((2 * lcs) / total) * 100);
}

/**
 * Deterministic 0-100 partial substring similarity scorer approximating
 * rapidfuzz.fuzz.partial_ratio for client-side pre-submit anti-copy checks.
 */
export function partialRatio(needle: string, haystack: string): number {
  const s1 = needle.trim().toLowerCase();
  const s2 = haystack.trim().toLowerCase();
  if (!s1 || !s2) {
    return 0;
  }

  const shorter = s1.length <= s2.length ? s1 : s2;
  const longer = s1.length <= s2.length ? s2 : s1;

  if (longer.includes(shorter)) {
    return 100;
  }

  const m = shorter.length;
  const n = longer.length;
  const candidateStarts = new Set<number>([0, Math.max(0, n - m)]);

  // Collect window start alignments from matching n-grams (or bigrams for short strings).
  const gramLen = m >= 4 ? 3 : 1;
  const gramPositions = new Map<string, number[]>();
  for (let i = 0; i <= m - gramLen; i += 1) {
    const gram = shorter.slice(i, i + gramLen);
    const list = gramPositions.get(gram);
    if (list) {
      if (list.length < 8) {
        list.push(i);
      }
    } else {
      gramPositions.set(gram, [i]);
    }
  }

  for (let j = 0; j <= n - gramLen; j += 1) {
    const gram = longer.slice(j, j + gramLen);
    const positions = gramPositions.get(gram);
    if (!positions) {
      continue;
    }
    for (const i of positions) {
      const start = Math.max(0, Math.min(n - m, j - i));
      candidateStarts.add(start);
      if (candidateStarts.size >= 40) {
        break;
      }
    }
    if (candidateStarts.size >= 40) {
      break;
    }
  }

  let best = 0;
  for (const start of candidateStarts) {
    const window = longer.slice(start, start + m);
    const score = indelRatioPercent(shorter, window);
    if (score > best) {
      best = score;
      if (best === 100) {
        break;
      }
    }
  }

  return best;
}
