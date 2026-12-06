"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, msg, type AnalysisRow } from "@/lib/api";

type Ctx = {
  analyses: AnalysisRow[]; current: AnalysisRow | null; select: (id: string) => void;
  loading: boolean; error: string | null; reload: () => void;
};
const C = createContext<Ctx | null>(null);
const KEY = "trace.analysis";

export function AnalysisProvider({ children }: { children: ReactNode }) {
  const [analyses, setAnalyses] = useState<AnalysisRow[]>([]);
  const [id, setId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(() => {
    setLoading(true);
    setError(null);
    api.analyses()
      .then((rows) => {
        setAnalyses(rows);
        const saved = localStorage.getItem(KEY);
        setId((prev) => [prev, saved].find((x) => x && rows.some((r) => r.analysis_id === x)) ?? rows[0]?.analysis_id ?? null);
      })
      .catch((e) => setError(msg(e)))
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    reload();
  }, [reload]);

  const select = useCallback((v: string) => {
    setId(v);
    localStorage.setItem(KEY, v);
  }, []);
  const current = useMemo(() => analyses.find((a) => a.analysis_id === id) ?? null, [analyses, id]);
  const value = useMemo(() => ({ analyses, current, select, loading, error, reload }), [analyses, current, select, loading, error, reload]);
  return <C.Provider value={value}>{children}</C.Provider>;
}

export function useAnalysis() {
  const v = useContext(C);
  if (!v) throw new Error("useAnalysis must be used inside AnalysisProvider");
  return v;
}
