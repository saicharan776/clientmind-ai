"use client";

import { useClientMind } from "@/hooks/useClientMindStore";
import { CheckCircle2, AlertTriangle, Info, X } from "lucide-react";

const TONE_STYLE = {
  indigo: "border-indigo-200 bg-indigo-50 text-indigo-900",
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-900",
  amber: "border-amber-200 bg-amber-50 text-amber-900",
  rose: "border-rose-200 bg-rose-50 text-rose-900",
};

export function ToastStack() {
  const { toasts, dismissToast } = useClientMind();


  return (
    <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-[calc(100%_-_2rem)] max-w-sm flex-col gap-2">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={`pointer-events-auto animate-fade-in flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs font-medium shadow-lg ${TONE_STYLE[toast.tone]}`}
          role="status"
        >
          <div className="flex items-center gap-2.5">
            {toast.tone === "emerald" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            ) : toast.tone === "amber" || toast.tone === "rose" ? (
              <AlertTriangle className="h-4 w-4 shrink-0" />
            ) : (
              <Info className="h-4 w-4 shrink-0 text-indigo-600" />
            )}
            <span>{toast.title}</span>
          </div>
          <button
            type="button"
            onClick={() => dismissToast(toast.id)}
            aria-label="Dismiss notification"
            className="rounded p-0.5 opacity-60 hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
