import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { toastStore, useToast, type ToastItem } from "../hooks/useToast";

export function ToastStack() {
  const toasts = useToast();
  if (toasts.length === 0) return null;
  return (
    <div className="toast-stack" role="region" aria-live="polite">
      {toasts.map((toast) => (
        <Toast key={toast.id} toast={toast} />
      ))}
    </div>
  );
}

function Toast({ toast }: { toast: ToastItem }) {
  const Icon =
    toast.kind === "error" ? AlertTriangle : toast.kind === "warn" ? AlertTriangle : toast.kind === "info" ? Info : CheckCircle2;
  return (
    <div className={`toast ${toast.kind}`} role="alert">
      <Icon size={18} aria-hidden />
      <div style={{ flex: 1, minWidth: 0 }}>
        <strong style={{ display: "block", fontSize: "0.92rem" }}>{toast.title}</strong>
        {toast.message ? (
          <span style={{ fontSize: "0.82rem", color: "var(--muted)" }}>{toast.message}</span>
        ) : null}
      </div>
      <button
        type="button"
        className="toast-close"
        onClick={() => toastStore.dismiss(toast.id)}
        aria-label="Dismiss notification"
      >
        <X size={14} />
      </button>
    </div>
  );
}
