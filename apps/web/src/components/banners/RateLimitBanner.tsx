import { useEffect, useState } from "react";
import { Clock } from "lucide-react";

interface Props {
  retryAfterSeconds: number | null;
  onClear?: () => void;
}

export function RateLimitBanner({ retryAfterSeconds, onClear }: Props) {
  const [remaining, setRemaining] = useState<number>(retryAfterSeconds ?? 30);

  useEffect(() => {
    setRemaining(retryAfterSeconds ?? 30);
  }, [retryAfterSeconds]);

  useEffect(() => {
    if (remaining <= 0) {
      onClear?.();
      return;
    }
    const id = window.setInterval(() => setRemaining((r) => Math.max(0, r - 1)), 1000);
    return () => window.clearInterval(id);
  }, [remaining, onClear]);

  if (remaining <= 0) return null;
  return (
    <div className="global-banner" role="status">
      <Clock size={16} style={{ verticalAlign: "-3px", marginRight: 6 }} />
      Rate limit reached. Retry in <strong>{remaining}s</strong>. Pause automations or contact ops if this persists.
      <button type="button" onClick={onClear}>Dismiss</button>
    </div>
  );
}
