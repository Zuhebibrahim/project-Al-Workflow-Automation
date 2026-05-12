import { ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { KNOWN_DEV_TOKENS, getStoredToken } from "../../api";

const APP_ENV = (import.meta.env.VITE_APP_ENV ?? "local") as string;

export function DevTokenWarning() {
  const [dismissed, setDismissed] = useState(false);
  const [token, setToken] = useState<string>("");

  useEffect(() => {
    setToken(getStoredToken());
  }, []);

  if (dismissed) return null;
  if (APP_ENV === "local" || APP_ENV === "test") return null;
  if (!KNOWN_DEV_TOKENS.has(token)) return null;

  return (
    <div className="global-banner danger" role="status">
      <ShieldAlert size={16} style={{ verticalAlign: "-3px", marginRight: 6 }} />
      <strong>Dev token in use ({token})</strong> against a non-local environment ({APP_ENV}).
      Rotate to a real bearer / OIDC session before going to production.
      <button type="button" onClick={() => setDismissed(true)}>Dismiss</button>
    </div>
  );
}
