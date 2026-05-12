import { Coins } from "lucide-react";
import type { BudgetStatus } from "../../api";

interface Props {
  status: BudgetStatus | null;
}

export function BudgetExceededBanner({ status }: Props) {
  if (!status || status.code === "ok") return null;
  const isExceeded = status.code === "budget_exceeded";
  return (
    <div className={`global-banner ${isExceeded ? "danger" : ""}`} role="status">
      <Coins size={16} style={{ verticalAlign: "-3px", marginRight: 6 }} />
      {isExceeded ? (
        <>
          <strong>LLM budget exhausted</strong> for the day ({status.percent_used.toFixed(0)}% used).
          New workflows fall back to deterministic heuristics until 00:00 UTC or
          an admin raises the cap.
        </>
      ) : (
        <>
          Approaching daily LLM cap ({status.percent_used.toFixed(0)}% used).
          Plan large batches accordingly.
        </>
      )}
    </div>
  );
}
