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
          <strong>Budget cap hit</strong> ({status.percent_used.toFixed(0)}% used). Heuristics only until UTC midnight or a higher cap.
        </>
      ) : (
        <>
          Near daily cap ({status.percent_used.toFixed(0)}%).
        </>
      )}
    </div>
  );
}
