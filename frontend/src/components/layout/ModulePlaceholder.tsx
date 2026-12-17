export function ModulePlaceholder({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="space-y-6">
      <header className="border-b border-slate-200 pb-5">
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            {title}
          </h1>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
            {phase}
          </span>
        </div>
        <p className="mt-1 text-sm text-slate-600">{description}</p>
      </header>

      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
        <p className="text-sm font-medium text-slate-800">
          Scheduled for {phase}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Route and navigation shell verified in Phase 1. Backend endpoints and live data bindings will be connected in {phase}.
        </p>
      </div>
    </div>
  );
}
