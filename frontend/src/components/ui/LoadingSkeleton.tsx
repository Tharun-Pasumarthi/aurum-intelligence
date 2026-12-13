interface LoadingSkeletonProps {
  variant?: "cards" | "table" | "chart";
  count?: number;
}

export function LoadingSkeleton({ variant = "cards", count = 4 }: LoadingSkeletonProps) {
  if (variant === "chart") {
    return (
      <div className="h-80 w-full animate-pulse rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-4 h-4 w-48 rounded bg-slate-800" />
        <div className="h-60 w-full rounded-lg bg-slate-800/50" />
      </div>
    );
  }

  if (variant === "table") {
    return (
      <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="h-4 w-40 animate-pulse rounded bg-slate-800" />
        {Array.from({ length: count }).map((_, idx) => (
          <div key={idx} className="h-10 w-full animate-pulse rounded bg-slate-800/60" />
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="h-28 animate-pulse rounded-xl border border-slate-800 bg-slate-900/70 p-4"
        >
          <div className="h-3 w-24 rounded bg-slate-800" />
          <div className="mt-4 h-6 w-32 rounded bg-slate-800" />
          <div className="mt-3 h-3 w-20 rounded bg-slate-800/70" />
        </div>
      ))}
    </div>
  );
}
