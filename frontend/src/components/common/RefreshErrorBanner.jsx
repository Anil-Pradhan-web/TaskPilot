import { AlertTriangle, RotateCcw, X } from 'lucide-react';

export default function RefreshErrorBanner({ message, onRetry, onDismiss }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-2 rounded border border-amber-800/40 bg-amber-950/30 px-3.5 py-2.5 text-xs text-amber-200"
    >
      <span className="flex min-w-0 items-center gap-2">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
        <span className="leading-snug">
          Showing last loaded data. Refresh failed: {message}
        </span>
      </span>
      <span className="flex items-center gap-1.5 shrink-0">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1 rounded border border-amber-700/50 px-2 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-amber-200 hover:bg-amber-900/40 cursor-pointer"
          >
            <RotateCcw className="h-3 w-3" />
            Retry
          </button>
        )}
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss refresh error"
            className="rounded p-1 text-amber-300 hover:bg-amber-900/40 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </span>
    </div>
  );
}
