import type { ReactNode } from "react";
import { useState } from "react";
import {
  ActivitySquare,
  AlertOctagon,
  Boxes,
  Cable,
  Gauge,
  Inbox,
  PlusSquare,
  Settings,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";
import {
  getStoredOrg,
  getStoredToken,
  setStoredOrg,
  setStoredToken,
  type Principal,
  type Role,
} from "../api";
import { hasRole } from "../hooks/usePrincipal";

export type ViewId =
  | "inbox"
  | "review"
  | "submissions"
  | "new"
  | "knowledge"
  | "connectors"
  | "metrics"
  | "dlq"
  | "settings";

interface NavItem {
  id: ViewId;
  label: string;
  icon: ReactNode;
  requires?: Role;
}

interface Props {
  active: ViewId;
  onChange: (id: ViewId) => void;
  principal: Principal | null;
  children: ReactNode;
}

const PRIMARY_NAV: NavItem[] = [
  { id: "inbox", label: "Inbox", icon: <Workflow size={16} /> },
  { id: "review", label: "Review", icon: <ShieldCheck size={16} />, requires: "reviewer" },
  { id: "submissions", label: "Mine", icon: <Inbox size={16} /> },
  { id: "new", label: "New", icon: <PlusSquare size={16} /> },
  { id: "knowledge", label: "Library", icon: <Boxes size={16} /> },
  { id: "metrics", label: "Metrics", icon: <Gauge size={16} /> },
];

const ADMIN_NAV: NavItem[] = [
  { id: "connectors", label: "Connectors", icon: <Cable size={16} />, requires: "admin" },
  { id: "dlq", label: "DLQ", icon: <AlertOctagon size={16} />, requires: "admin" },
  { id: "settings", label: "Settings", icon: <Settings size={16} />, requires: "admin" },
];

function visibleNav(items: NavItem[], principal: Principal | null): NavItem[] {
  return items.filter((item) => {
    if (!item.requires) return true;
    if (!principal) return false;
    return hasRole(principal.role, item.requires);
  });
}

export function Layout({ active, onChange, principal, children }: Props) {
  const [token, setToken] = useState(getStoredToken());
  const [org, setOrg] = useState(getStoredOrg());

  const primaryTabs = visibleNav(PRIMARY_NAV, principal);
  const adminTabs = visibleNav(ADMIN_NAV, principal);

  return (
    <main className="app-shell">
      <header className="top-bar">
        <div className="brand">
          <Sparkles size={20} />
          <div className="brand-lockup">
            <h1 className="brand-title">Northstar</h1>
            <p className="brand-tagline muted">Agents, retrieval, approvals.</p>
          </div>
        </div>
        <div className="identity">
          {principal && (
            <div className="identity-principal">
              <strong>{principal.principal}</strong>
              <span className={`status-pill ${principal.role === "admin" ? "accent" : "neutral"}`}>
                {principal.role}
              </span>
            </div>
          )}
          <details className="session-details">
            <summary>Session</summary>
            <div className="session-body identity-fields">
              <label>
                <span>Org</span>
                <input
                  value={org}
                  onChange={(event) => {
                    setOrg(event.target.value);
                    setStoredOrg(event.target.value);
                  }}
                />
              </label>
              <label>
                <span>Token</span>
                <input
                  value={token}
                  type="password"
                  onChange={(event) => {
                    setToken(event.target.value);
                    setStoredToken(event.target.value);
                  }}
                />
              </label>
            </div>
          </details>
        </div>
      </header>

      <div className="nav-rows">
        <nav className="tab-nav" role="tablist" aria-label="Main">
          {primaryTabs.map((item) => (
            <button
              key={item.id}
              role="tab"
              aria-selected={item.id === active}
              className={`tab ${item.id === active ? "active" : ""}`}
              onClick={() => onChange(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        {adminTabs.length > 0 && (
          <nav className="tab-nav tab-nav-secondary" role="tablist" aria-label="Admin">
            {adminTabs.map((item) => (
              <button
                key={item.id}
                role="tab"
                aria-selected={item.id === active}
                className={`tab ${item.id === active ? "active" : ""}`}
                onClick={() => onChange(item.id)}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
        )}
      </div>

      <section className="view-area">{children}</section>

      <footer className="footer">
        <ActivitySquare size={14} />
        <span>Northstar</span>
      </footer>
    </main>
  );
}
