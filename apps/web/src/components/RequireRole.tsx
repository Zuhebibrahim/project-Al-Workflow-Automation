import type { ReactNode } from "react";
import { ShieldAlert } from "lucide-react";
import type { Principal, Role } from "../api";
import { hasRole } from "../hooks/usePrincipal";

interface Props {
  principal: Principal | null;
  required: Role;
  children: ReactNode;
}

/**
 * Render-time role guard. The backend is still the source of truth — these
 * routes are also gated server-side via `make_secure_router(require_role=...)`
 * — but the SPA hides the surface to avoid a confusing 403 round-trip and
 * to keep nav semantics honest for the current user.
 */
export function RequireRole({ principal, required, children }: Props) {
  if (principal && hasRole(principal.role, required)) {
    return <>{children}</>;
  }
  return (
    <div className="panel" style={{ display: "grid", gap: 12, padding: 32 }}>
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 10,
          color: "var(--amber)",
        }}
      >
        <ShieldAlert size={20} />
        <h2 style={{ margin: 0 }}>Not authorized</h2>
      </div>
      <p className="muted" style={{ margin: 0 }}>
        This area requires the <strong>{required}</strong> role.
        {principal ? (
          <>
            {" "}You are signed in as <strong>{principal.principal}</strong> with role{" "}
            <strong>{principal.role}</strong>.
          </>
        ) : (
          <> No principal could be resolved — your session may have expired.</>
        )}
      </p>
    </div>
  );
}
