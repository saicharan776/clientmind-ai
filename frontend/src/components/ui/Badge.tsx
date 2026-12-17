import React from "react";

export type BadgeVariant =
  | "indigo"
  | "violet"
  | "emerald"
  | "teal"
  | "amber"
  | "rose"
  | "sky"
  | "slate";

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-200/80",
  violet: "bg-violet-50 text-violet-700 ring-violet-200/80",
  emerald: "bg-emerald-50 text-emerald-700 ring-emerald-200/80",
  teal: "bg-teal-50 text-teal-700 ring-teal-200/80",
  amber: "bg-amber-50 text-amber-800 ring-amber-200/80",
  rose: "bg-rose-50 text-rose-700 ring-rose-200/80",
  sky: "bg-sky-50 text-sky-700 ring-sky-200/80",
  slate: "bg-slate-100 text-slate-700 ring-slate-200/80",
};

export function Badge({
  children,
  variant = "slate",
  className = "",
}: {
  children: React.ReactNode;
  variant?: BadgeVariant;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${VARIANT_CLASSES[variant]} ${className}`}
    >
      {children}
    </span>
  );
}
