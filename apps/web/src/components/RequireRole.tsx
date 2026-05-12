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
 * Render-time role guard. Backend still enforces access; this only hides nav
 * targets so users do not hit a bare 403.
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
        <strong>{required}</strong> role required.
        {principal ? (
          <>
            {" "}
            You are <strong>{principal.principal}</strong> ({principal.role}).
          </>
        ) : (
          <> No session.</>
        )}
      </p>
    </div>
  );
}
