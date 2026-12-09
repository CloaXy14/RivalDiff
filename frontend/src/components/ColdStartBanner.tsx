import { useEffect, useState } from "react";

export interface ColdStartBannerProps {
  healthStatus?: "waking" | "ready";
}

const COLD_START_DELAY_MS = 600;
const RETRY_INTERVAL_MS = 3000;

export function ColdStartBanner({ healthStatus }: ColdStartBannerProps) {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (healthStatus !== undefined) {
      setVisible(healthStatus === "waking");
      return;
    }

    if (typeof fetch !== "function") {
      return;
    }

    let cancelled = false;
    let activeController: AbortController | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const env = (import.meta as ImportMeta & {
      env?: { VITE_API_BASE_URL?: string };
    }).env;
    const baseUrl = (env?.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");
    const healthzUrl = `${baseUrl}/healthz`;

    const delayTimer = setTimeout(() => {
      if (!cancelled) {
        setVisible(true);
      }
    }, COLD_START_DELAY_MS);

    const probe = async () => {
      if (cancelled) {
        return;
      }
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;

      try {
        const res = await fetch(healthzUrl, {
          method: "GET",
          signal: controller.signal,
        });
        if (cancelled) {
          return;
        }
        if (res.ok) {
          clearTimeout(delayTimer);
          setVisible(false);
          return;
        }
        setVisible(true);
      } catch (err) {
        if (cancelled) {
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setVisible(true);
      }

      if (!cancelled) {
        retryTimer = setTimeout(() => {
          void probe();
        }, RETRY_INTERVAL_MS);
      }
    };

    void probe();

    return () => {
      cancelled = true;
      clearTimeout(delayTimer);
      if (retryTimer !== null) {
        clearTimeout(retryTimer);
      }
      activeController?.abort();
    };
  }, [healthStatus]);

  if (!visible) {
    return null;
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="border-b border-sky-300 bg-sky-50 text-sky-950"
    >
      <div className="mx-auto flex max-w-5xl items-center gap-2 px-4 py-2 text-xs font-medium sm:px-6">
        <span
          aria-hidden="true"
          className="inline-block h-2 w-2 shrink-0 animate-pulse rounded-full bg-sky-700"
        />
        <p>
          Waking up free-tier backend (~45 s on cold start)… Or try Replay mode once ready.
        </p>
      </div>
    </div>
  );
}
