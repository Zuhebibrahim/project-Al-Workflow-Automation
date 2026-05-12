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

const NAV: NavItem[] = [
  { id: "inbox", label: "Inbox", icon: <Workflow size={16} /> },
  { id: "review", label: "Review queue", icon: <ShieldCheck size={16} />, requires: "reviewer" },
  { id: "submissions", label: "My submissions", icon: <Inbox size={16} /> },
  { id: "new", label: "New workflow", icon: <PlusSquare size={16} /> },
  { id: "knowledge", label: "Knowledge", icon: <Boxes size={16} /> },
  { id: "connectors", label: "Connectors", icon: <Cable size={16} />, requires: "admin" },
  { id: "metrics", label: "Reliability", icon: <Gauge size={16} /> },
  { id: "dlq", label: "Dead-letter", icon: <AlertOctagon size={16} />, requires: "admin" },
  { id: "settings", label: "Settings", icon: <Settings size={16} />, requires: "admin" },
];

export function Layout({ active, onChange, principal, children }: Props) {
  const [token, setToken] = useState(getStoredToken());
  const [org, setOrg] = useState(getStoredOrg());

  // Treat unknown principal as "show everything" so the user can see the
  // surface they probably have access to while /auth/me resolves; the
  // server still enforces the real gate. After resolution, filter.
  const visible = NAV.filter((item) => {
    if (!item.requires) return true;
    if (!principal) return false;
    return hasRole(principal.role, item.requires);
  });

  return (
    <main className="app-shell">
      <header className="top-bar">
        <div className="brand">
          <Sparkles size={20} />
          <div className="brand-lockup">
            <p className="eyebrow">Enterprise AI Workflow</p>
            <h1 className="brand-title">Operations Console</h1>
            <p className="brand-tagline">Audited agents, grounded answers, human-in-the-loop.</p>
          </div>
        </div>
        <div className="identity">
          {principal && (
            <div className="identity-principal">
              <span className="eyebrow">Signed in</span>
              <strong>{principal.principal}</strong>
              <span className={`status-pill ${principal.role === "admin" ? "accent" : "neutral"}`}>
                {principal.role}
              </span>
            </div>
          )}
          <label>
            <span>Organization</span>
            <input
              value={org}
              onChange={(event) => {
                setOrg(event.target.value);
                setStoredOrg(event.target.value);
              }}
            />
          </label>
          <label>
            <span>API token</span>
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
      </header>

      <nav className="tab-nav" role="tablist">
        {visible.map((item) => (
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

      <section className="view-area">{children}</section>

      <footer className="footer">
        <ActivitySquare size={14} />
        <span>Embedded AI agents with RAG, human approvals, and audited connectors.</span>
      </footer>
    </main>
  );
}
