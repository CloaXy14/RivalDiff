import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Link,
  Route,
  Routes,
  useMatch,
} from "react-router-dom";
import { ByokModal } from "./components/ByokModal";
import { ColdStartBanner } from "./components/ColdStartBanner";
import { FrugalityMeter } from "./components/FrugalityMeter";
import { ReplayBanner } from "./components/ReplayBanner";
import { useRunQuery } from "./lib/api";
import { ByokProvider } from "./lib/byok";
import Audit from "./pages/Audit";
import Gate from "./pages/Gate";
import NoChange from "./pages/NoChange";
import Outputs from "./pages/Outputs";
import Progress from "./pages/Progress";
import Setup from "./pages/Setup";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function BrandMark() {
  return (
    <svg
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0 text-slate-900"
    >
      <rect
        x="3"
        y="4"
        width="11"
        height="14"
        rx="2"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <rect
        x="10"
        y="6"
        width="11"
        height="14"
        rx="2"
        fill="#F8FAFC"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M13 11h5M13 14.5h3.5"
        stroke="#0F766E"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

function Header() {
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <Link
          to="/"
          className="flex items-center gap-2.5 rounded-md text-slate-900 hover:text-slate-700"
        >
          <BrandMark />
          <span className="text-base font-semibold tracking-tight">
            RivalDiff
          </span>
        </Link>

        <div className="flex flex-wrap items-center gap-2.5">
          <ByokModal />
          <FrugalityMeter />
        </div>
      </div>
    </header>
  );
}

function ActiveReplayBanner() {
  const match = useMatch("/run/:id/*");
  const runId = match?.params.id;
  const { data: run } = useRunQuery(runId);

  const visible = Boolean(
    run &&
      (run.mode === "replay" ||
        run.signals.some((s) => s.replayed) ||
        run.llm_calls.some((c) => c.replayed)),
  );

  return <ReplayBanner visible={visible} recordedAt={run?.created_at} />;
}

export function AppRoutes() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-slate-900 focus:px-3 focus:py-2 focus:text-sm focus:text-white"
      >
        Skip to main content
      </a>

      <Header />
      <ColdStartBanner />
      <ActiveReplayBanner />

      <main
        id="main-content"
        className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6 sm:py-10"
      >
        <Routes>
          <Route path="/" element={<Setup />} />
          <Route path="/run/:id" element={<Progress />} />
          <Route path="/run/:id/no-change" element={<NoChange />} />
          <Route path="/run/:id/gate" element={<Gate />} />
          <Route path="/run/:id/outputs" element={<Outputs />} />
          <Route path="/run/:id/audit" element={<Audit />} />
        </Routes>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs text-slate-600 sm:px-6">
          <span>
            RivalDiff · MIT License ·{" "}
            <a
              href="https://github.com/CloaXy14/RivalDiff/blob/main/docs/responsible-ai.md#privacy-notice"
              target="_blank"
              rel="noopener noreferrer"
              className="underline hover:text-slate-900"
            >
              Privacy notice
            </a>
          </span>
          <span className="tabular-nums">
            €0.00 runtime · free-tier &amp; open-weight models only
          </span>
        </div>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ByokProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ByokProvider>
    </QueryClientProvider>
  );
}
