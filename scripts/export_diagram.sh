#!/usr/bin/env bash
set -euo pipefail

CHECK_MODE=0
POSITIONAL=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)
      CHECK_MODE=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--check] [input_mmd] [output_svg] [output_png]"
      echo "  Defaults: docs/architecture.mmd docs/architecture.svg docs/architecture.png"
      echo "  Env: MMDC_BIN overrides the Mermaid CLI executable; ALLOW_MISSING_TOOLS=1 skips hard failure."
      exit 0
      ;;
    -*)
      echo "ERROR: Unknown option: $1" >&2
      exit 1
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

if [[ ${#POSITIONAL[@]} -gt 3 ]]; then
  echo "ERROR: Expected at most 3 positional arguments: [input_mmd] [output_svg] [output_png]" >&2
  exit 1
fi

INPUT_MMD="${POSITIONAL[0]:-docs/architecture.mmd}"
OUT_SVG="${POSITIONAL[1]:-docs/architecture.svg}"
OUT_PNG="${POSITIONAL[2]:-docs/architecture.png}"
ALLOW_MISSING="${ALLOW_MISSING_TOOLS:-0}"

MMDC_CMD=()
if [[ -n "${MMDC_BIN:-}" ]]; then
  if [[ -x "$MMDC_BIN" ]] || command -v "$MMDC_BIN" >/dev/null 2>&1; then
    MMDC_CMD=("$MMDC_BIN")
  fi
elif command -v mmdc >/dev/null 2>&1; then
  MMDC_CMD=("mmdc")
elif command -v npx >/dev/null 2>&1; then
  # Pinned: mermaid-cli 12 replaced -w with --size.
  MMDC_CMD=("npx" "-y" "-p" "@mermaid-js/mermaid-cli@12.2.0" "mmdc")
fi

MISSING_INPUT=0
MISSING_TOOL=0

if [[ ! -f "$INPUT_MMD" ]]; then
  MISSING_INPUT=1
fi

if [[ ${#MMDC_CMD[@]} -eq 0 ]]; then
  MISSING_TOOL=1
fi

if [[ "$CHECK_MODE" -eq 1 ]]; then
  if [[ "$MISSING_INPUT" -eq 1 ]]; then
    echo "CHECK: Mermaid input '$INPUT_MMD' not present yet (scheduled for Phase 8)."
  else
    echo "CHECK: Found Mermaid input '$INPUT_MMD'."
  fi
  if [[ "$MISSING_TOOL" -eq 1 ]]; then
    echo "CHECK: Mermaid CLI (mmdc) not installed locally; install @mermaid-js/mermaid-cli or set MMDC_BIN to render."
  else
    echo "CHECK: Found Mermaid CLI (${MMDC_CMD[*]})."
  fi
  echo "CHECK OK: targets svg='$OUT_SVG' png='$OUT_PNG'."
  exit 0
fi

if [[ "$MISSING_INPUT" -eq 1 ]]; then
  if [[ "$ALLOW_MISSING" == "1" ]]; then
    echo "SKIP: Mermaid input '$INPUT_MMD' not present yet (scheduled for Phase 8)."
    exit 0
  fi
  echo "ERROR: Mermaid input file '$INPUT_MMD' not found (scheduled for Phase 8; run with --check or pass an existing .mmd file)." >&2
  exit 1
fi

if [[ "$MISSING_TOOL" -eq 1 ]]; then
  if [[ "$ALLOW_MISSING" == "1" ]]; then
    echo "SKIP: Mermaid CLI (mmdc) not installed locally."
    exit 0
  fi
  echo "ERROR: Mermaid CLI (mmdc) not found. Install @mermaid-js/mermaid-cli (npm i -g @mermaid-js/mermaid-cli) or set MMDC_BIN." >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT_SVG")" "$(dirname "$OUT_PNG")"

"${MMDC_CMD[@]}" -i "$INPUT_MMD" -o "$OUT_SVG"
"${MMDC_CMD[@]}" -i "$INPUT_MMD" -o "$OUT_PNG" -b white --size 2400

echo "Exported $OUT_SVG and $OUT_PNG from $INPUT_MMD"
