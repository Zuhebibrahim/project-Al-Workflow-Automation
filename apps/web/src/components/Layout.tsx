import type { ReactNode } from "react";
import { useState } from "react";
import {
  ActivitySquare,
  AlertOctagon,
  Boxes,
  Cable,
  Gauge,
  PlusSquare,
  Sparkles,
  Workflow,
} from "lucide-react";
import { getStoredOrg, getStoredToken, setStoredOrg, setStoredToken } from "../api";

export type ViewId =
  | "inbox"
  | "new"
  | "knowledge"
  | "connectors"
  | "metrics"
  | "dlq";

interface Props {
  active: ViewId;
  onChange: (id: ViewId) => void;
  children: ReactNode;
}

const NAV: { id: ViewId; label: string; icon: ReactNode }[] = [
  { id: "inbox", label: "Inbox", icon: <Workflow size={16} /> },
  { id: "new", label: "New workflow", icon: <PlusSquare size={16} /> },
  { id: "knowledge", label: "Knowledge", icon: <Boxes size={16} /> },
  { id: "connectors", label: "Connectors", icon: <Cable size={16} /> },
  { id: "metrics", label: "Reliability", icon: <Gauge size={16} /> },
  { id: "dlq", label: "Dead-letter", icon: <AlertOctagon size={16} /> },
];

export function Layout({ active, onChange, children }: Props) {
  const [token, setToken] = useState(getStoredToken());
  const [org, setOrg] = useState(getStoredOrg());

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
        {NAV.map((item) => (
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
