interface PhasePlaceholderPageProps {
  title: string;
  phase: string;
  description: string;
}

export function PhasePlaceholderPage({ title, phase, description }: PhasePlaceholderPageProps) {
  return (
    <div className="bg-white rounded-xl border border-slate-200 p-8 max-w-2xl">
      <span className="inline-block rounded-full bg-academic-100 px-3 py-1 text-xs font-semibold text-academic-700">
        Scheduled for {phase}
      </span>
      <h1 className="mt-3 text-xl font-bold text-slate-900">{title}</h1>
      <p className="mt-2 text-sm text-slate-600">{description}</p>
    </div>
  );
}
