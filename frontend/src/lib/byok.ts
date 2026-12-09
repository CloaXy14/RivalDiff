import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type { ByokProvider as ByokProviderName } from "./schemas";

export interface ByokState {
  provider: ByokProviderName | null;
  apiKey: string;
}

export interface ByokContextValue {
  provider: ByokProviderName | null;
  apiKey: string;
  hasByok: boolean;
  setByok: (provider: ByokProviderName, apiKey: string) => void;
  clearByok: () => void;
  getHeaders: () => Record<string, string>;
}

const ByokContext = createContext<ByokContextValue | null>(null);

const INITIAL_BYOK_STATE: ByokState = {
  provider: null,
  apiKey: "",
};

export function ByokProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<ByokState>(INITIAL_BYOK_STATE);

  const setByok = useCallback((provider: ByokProviderName, apiKey: string) => {
    const trimmed = apiKey.trim();
    if (!trimmed) {
      setState(INITIAL_BYOK_STATE);
      return;
    }
    setState({ provider, apiKey: trimmed });
  }, []);

  const clearByok = useCallback(() => {
    setState(INITIAL_BYOK_STATE);
  }, []);

  const getHeaders = useCallback((): Record<string, string> => {
    const trimmed = state.apiKey.trim();
    if (!state.provider || trimmed.length === 0) {
      return {};
    }
    return {
      "X-RivalDiff-BYOK-Provider": state.provider,
      "X-RivalDiff-BYOK-Key": trimmed,
    };
  }, [state.apiKey, state.provider]);

  const value = useMemo<ByokContextValue>(
    () => ({
      provider: state.provider,
      apiKey: state.apiKey,
      hasByok: state.provider !== null && state.apiKey.trim().length > 0,
      setByok,
      clearByok,
      getHeaders,
    }),
    [clearByok, getHeaders, setByok, state.apiKey, state.provider],
  );

  return createElement(ByokContext.Provider, { value }, children);
}

export function useByok(): ByokContextValue {
  const ctx = useContext(ByokContext);
  if (!ctx) {
    throw new Error("useByok must be used within a ByokProvider");
  }
  return ctx;
}
