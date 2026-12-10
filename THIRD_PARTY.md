# Third-Party Libraries, Templates, and Tooling

RivalDiff builds on pre-existing open-source libraries, templates, and developer tools. Each component below is used under its own license. No paid vendor SDKs (`openai`, `anthropic`, etc.) are included.

## Project Template

| Item | Source | Role | License |
|---|---|---|---|
| Vite React-TypeScript (`react-ts`) template | `npm create vite@latest` | Initial SPA build configuration and entry scaffold for `frontend/` (adapted for RivalDiff) | MIT |

## Backend Python Dependencies (`backend/pyproject.toml`)

Python 3.12 runtime and standard library (`difflib`, `html`, `ipaddress`, `json`, `re`, `socket`, `unicodedata`, `urllib.parse`, `urllib.robotparser`, `hashlib`) are licensed under the Python Software Foundation License (`PSF`).

### Runtime

| Package | Role | License |
|---|---|---|
| `fastapi` | Typed REST API framework and OpenAPI schema generation | MIT |
| `uvicorn[standard]` | ASGI HTTP server | BSD-3-Clause |
| `pydantic` | Strict data validation and LLM output schemas | MIT |
| `pydantic-settings` | Environment configuration parsing | MIT |
| `httpx` | Async HTTP client for page fetching and raw REST LLM calls | BSD-3-Clause |
| `httpcore` | Transitive HTTP transport under `httpx`; `AsyncNetworkBackend` used for pre-connect SSRF IP pinning in `url_guard.py` / `fetcher.py` | BSD-3-Clause |
| `beautifulsoup4` | HTML DOM parsing and boilerplate pruning | MIT |
| `lxml` | Fast HTML/XML parser backend for BeautifulSoup | BSD-3-Clause |
| `rapidfuzz` | Deterministic block-similarity pairing in `align.py` | MIT |
| `tiktoken` | `o200k_base` token estimation for frugality accounting | MIT |
| `jinja2` | Prompt rendering, template fallback synthesis, and Markdown exports | BSD-3-Clause |
| `sqlmodel` | SQLite persistence models and session layer | MIT |
| `slowapi` | Per-IP rate limiting on live runs | MIT |
| `structlog` | Structured JSON logging with secret-redaction processors | MIT / Apache-2.0 |
| `pyyaml` | Loading provider, noise-rule, lexicon, and denylist YAML configs | MIT |

### Development and Testing

| Package | Role | License |
|---|---|---|
| `pytest` | Unit, integration, and golden diff test runner | MIT |
| `pytest-asyncio` | Async test execution for FastAPI and `httpx` | Apache-2.0 |
| `respx` | Deterministic HTTP mocking for LLM router chaos tests | BSD-3-Clause |
| `hypothesis` | Property-based testing for normalizer idempotence | MPL-2.0 |
| `ruff` | Python linter and formatter | MIT |
| `mypy` | Static type checking (`--strict` on core, diff, and LLM modules) | MIT |
| `types-pyyaml` | Type stubs for `pyyaml` | Apache-2.0 |
| `pip-audit` | Dependency vulnerability auditing | Apache-2.0 |

## Frontend JavaScript Dependencies (`frontend/package.json`)

### Runtime

| Package | Role | License |
|---|---|---|
| `react` | UI component runtime | MIT |
| `react-dom` | DOM renderer for React | MIT |
| `react-router-dom` | Client-side routing across setup, progress, gate, outputs, and audit views | MIT |
| `@tanstack/react-query` | Server state caching and 1 s run-progress polling | MIT |
| `zod` | Client-side schema validation mirroring backend DTOs | MIT |
| `@radix-ui/react-dialog` | Accessible modal primitives (BYOK and confirmation dialogs) | MIT |
| `@radix-ui/react-radio-group` | Accessible keyboard-navigable radio controls for the Stance Gate | MIT |
| `@radix-ui/react-tooltip` | Accessible tooltip primitives | MIT |

### Development, Linting, and Testing

| Package | Role | License |
|---|---|---|
| `vite` | Development server and production bundler | MIT |
| `@vitejs/plugin-react` | React Fast Refresh and JSX transform for Vite | MIT |
| `typescript` | Static type checking for frontend code | Apache-2.0 |
| `tailwindcss` | Utility-first CSS framework | MIT |
| `postcss` | CSS processing pipeline | MIT |
| `autoprefixer` | Vendor-prefix CSS post-processor | MIT |
| `vitest` | Unit and component test runner | MIT |
| `@testing-library/react` | DOM-oriented React testing utilities | MIT |
| `@testing-library/jest-dom` | Custom DOM assertions for Vitest | MIT |
| `jsdom` | Browser DOM environment for Vitest | MIT |
| `eslint` | JavaScript and TypeScript linter | MIT |
| `@eslint/js` | Core ESLint rule presets | MIT |
| `typescript-eslint` | TypeScript parser and lint rules for ESLint | MIT |
| `eslint-plugin-react-hooks` | Rules of Hooks enforcement | MIT |
| `eslint-plugin-react-refresh` | Vite Fast Refresh export checks | MIT |

## E2E Testing (`e2e/package.json`)

| Package | Role | License |
|---|---|---|
| `@playwright/test` | Headless Chromium end-to-end smoke testing against `docker compose` | Apache-2.0 |

## Container Base Images & Services (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`)

| Image | Role | License |
|---|---|---|
| `python:3.12-slim` | Non-root Python 3.12 runtime image for FastAPI backend | Debian / PSF |
| `node:20-alpine` | Multi-stage Node.js 20 builder image for frontend Vite bundle | MIT / Alpine |
| `nginx:1.27-alpine` | Static SPA server and `/api` reverse-proxy runtime image | BSD-2-Clause |
| `ghcr.io/astral-sh/uv` | Fast deterministic Python package manager (`uv sync --frozen`) in backend build | MIT / Apache-2.0 |
| `ollama/ollama` | Optional local open-weight model runner (`--profile ollama` for `qwen3:8b`) | MIT |

## CI, Security, and Documentation Tooling

| Tool | Role | License |
|---|---|---|
| `gitleaks` | Secret detection in pre-commit hooks and GitHub Actions CI | MIT |
| `pre-commit` | Local Git hook runner | MIT |
| `@mermaid-js/mermaid-cli` | Rendering `docs/architecture.mmd` to SVG and PNG | MIT |
