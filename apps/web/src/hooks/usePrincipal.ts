import { useEffect, useState } from "react";
import { ApiError, fetchPrincipal, type Principal, type Role } from "../api";

const ROLE_ORDER: Role[] = ["viewer", "member", "reviewer", "admin"];

export function hasRole(role: Role | undefined, required: Role): boolean {
  if (!role) return false;
  return ROLE_ORDER.indexOf(role) >= ROLE_ORDER.indexOf(required);
}

export interface PrincipalState {
  principal: Principal | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

/**
 * Resolve the current API principal via `GET /auth/me`.
 *
 * Refetches on mount and whenever the stored token / org changes
 * (we listen for storage events so swapping creds in another tab
 * propagates here). Failures keep the previous value so a transient
 * 5xx does not blank out the nav.
 */
export function usePrincipal(): PrincipalState {
  const [principal, setPrincipal] = useState<Principal | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setLoading(true);
    try {
      const next = await fetchPrincipal();
      setPrincipal(next);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`${err.code}: ${err.message}`);
      } else {
        setError((err as Error).message);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
    function onStorage(event: StorageEvent) {
      if (event.key === "wp.auth.token" || event.key === "wp.auth.org") {
        void refresh();
      }
    }
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  return { principal, loading, error, refresh };
}
