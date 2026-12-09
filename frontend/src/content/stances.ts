export type Stance = "ignore" | "match" | "counter_position" | "double_down";

export interface FounderPositioning {
  product_name: string;
  positioning: string;
  icp: string;
  key_differentiator: string;
}

export interface StanceDefinition {
  id: Stance;
  label: string;
  upside: string;
  downside: string;
  bestWhen: string;
}

export const STANCE_CARDS: Record<Stance, StanceDefinition> = {
  ignore: {
    id: "ignore",
    label: "Ignore",
    upside: "Keeps roadmap and message focused",
    downside: "Late reaction if the signal turns out real",
    bestWhen: "The move targets a different ICP than yours",
  },
  match: {
    id: "match",
    label: "Match",
    upside: "Removes a sales objection fast",
    downside: "Margin pressure, commoditization, cedes the narrative",
    bestWhen: "The dimension is table stakes for your buyers",
  },
  counter_position: {
    id: "counter_position",
    label: "Counter-Position",
    upside: 'Turns their move into your differentiation ("still free for small agencies")',
    downside: "Needs proof; can sound defensive",
    bestWhen: "Their move creates a trade-off your ICP dislikes",
  },
  double_down: {
    id: "double_down",
    label: "Double Down on Differentiator",
    upside: "Strengthens your moat and message clarity",
    downside: "Fails if buyers don't value the differentiator",
    bestWhen: "Your differentiator is untouched by their move",
  },
};

export const STANCE_OPTIONS: StanceDefinition[] = [
  STANCE_CARDS.ignore,
  STANCE_CARDS.match,
  STANCE_CARDS.counter_position,
  STANCE_CARDS.double_down,
];

export const TALLYFLOW_DEMO_POSITIONING: FounderPositioning = {
  product_name: "Tallyflow",
  positioning:
    "Tallyflow turns async Slack check-ins into client-ready weekly progress reports for remote agencies. Agencies stop writing status emails by hand, and clients see progress every Friday.",
  icp: "Operations leads at remote digital agencies with 10–50 people in Europe.",
  key_differentiator:
    "Automatic client-facing reports from team check-ins, on flat agency pricing (€49/month up to 25 members, no per-seat fees).",
};

export const NEEDS_MORE_EVIDENCE_CHECKLIST: readonly string[] = [
  "Re-check this URL in 7 days",
  "Open the page in a private window from another region (A/B or geo test)",
  "Compare with the Wayback archive",
  "Ask 2 customers whether they've seen this offer",
];
