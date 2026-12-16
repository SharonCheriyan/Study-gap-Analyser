interface StateBannerProps {
  variant: "error" | "success" | "info";
  message: string;
}

const variantStyles: Record<StateBannerProps["variant"], string> = {
  error: "border-rose-200 bg-rose-50 text-rose-800",
  success: "border-emerald-200 bg-emerald-50 text-emerald-800",
  info: "border-blue-200 bg-blue-50 text-blue-800",
};

export function StateBanner({ variant, message }: StateBannerProps) {
  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      className={`rounded-lg border px-4 py-3 text-sm font-medium ${variantStyles[variant]}`}
    >
      {message}
    </div>
  );
}

export function LoadingSpinner({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-12 text-slate-600">
      <div className="h-5 w-5 animate-spin rounded-full border-2 border-academic-600 border-t-transparent" />
      <span className="text-sm font-medium">{label}</span>
    </div>
  );
}
