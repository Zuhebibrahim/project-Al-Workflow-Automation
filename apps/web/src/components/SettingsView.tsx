import { useEffect, useState } from "react";
import { CircleDollarSign, KeyRound, ShieldCheck, Users } from "lucide-react";
import {
  ApiError,
  fetchBudgetStatus,
  fetchMembers,
  fetchOidcProvider,
  upsertOidcProvider,
  type BudgetStatus,
  type Member,
  type OidcProviderIn,
  type OidcProviderOut,
  type Principal,
} from "../api";

type Tab = "idp" | "budgets" | "members";

interface Props {
  principal: Principal | null;
}

const TABS: { id: Tab; label: string; icon: React.ReactNode }[] = [
  { id: "idp", label: "Identity provider", icon: <KeyRound size={14} /> },
  { id: "budgets", label: "Budgets", icon: <CircleDollarSign size={14} /> },
  { id: "members", label: "Members", icon: <Users size={14} /> },
];

export function SettingsView({ principal }: Props) {
  const [tab, setTab] = useState<Tab>("idp");
  return (
    <section className="settings-view">
      <div className="panel">
        <div className="panel-heading">
          <h2>Settings</h2>
          <span>
            <ShieldCheck size={16} /> Admin
          </span>
        </div>
        <nav className="tab-nav settings-tab-nav" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={tab === t.id}
              className={`tab ${tab === t.id ? "active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.icon}
              <span>{t.label}</span>
            </button>
          ))}
        </nav>
      </div>

      {tab === "idp" && <IdpPanel principal={principal} />}
      {tab === "budgets" && <BudgetsPanel />}
      {tab === "members" && <MembersPanel />}
    </section>
  );
}

// ---------------------------------------------------------------------------
// IdP panel
// ---------------------------------------------------------------------------

function IdpPanel({ principal }: { principal: Principal | null }) {
  const [current, setCurrent] = useState<OidcProviderOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [issuer, setIssuer] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [defaultRole, setDefaultRole] = useState("member");
  const [roleMappingText, setRoleMappingText] = useState("{}");
  const [enabled, setEnabled] = useState(true);
  const [jit, setJit] = useState(true);

  useEffect(() => {
    let cancelled = false;
    fetchOidcProvider()
      .then((row) => {
        if (cancelled) return;
        setCurrent(row);
        if (row) {
          setIssuer(row.issuer);
          setClientId(row.client_id);
          setDefaultRole(row.default_role ?? "member");
          setRoleMappingText(JSON.stringify(row.role_mapping ?? {}, null, 2));
          setEnabled(row.enabled);
          setJit(row.jit_provision);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? `${err.code}: ${err.message}` : (err as Error).message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function save() {
    if (!principal) return;
    setSaving(true);
    setError(null);
    try {
      let mapping: Record<string, string> = {};
      if (roleMappingText.trim()) {
        const parsed = JSON.parse(roleMappingText);
        if (typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("Role mapping must be a JSON object");
        }
        mapping = parsed as Record<string, string>;
      }
      const payload: OidcProviderIn = {
        organization_id: principal.organization_id,
        issuer,
        client_id: clientId,
        client_secret: clientSecret || "***unchanged***",
        role_mapping: mapping,
        default_role: defaultRole || null,
        enabled,
        jit_provision: jit,
      };
      const next = await upsertOidcProvider(payload);
      setCurrent(next);
      setClientSecret("");
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : (err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="panel">
      <div className="section-eyebrow">
        <h3>OIDC identity provider</h3>
        <div className="rule" />
        <span>Per-tenant SSO</span>
      </div>
      {loading ? (
        <p className="muted">Loading…</p>
      ) : (
        <>
          <p className="muted">
            Configure your IdP's discovery URL, client credentials, and how the
            <code> roles</code> claim maps to internal roles. JIT provisioning creates a
            user record on first successful login.
          </p>
          {current && (
            <div className="chip-row">
              <span className={`status-pill ${current.enabled ? "running" : "neutral"}`}>
                {current.enabled ? "Enabled" : "Disabled"}
              </span>
              {current.jit_provision && <span className="chip">JIT provisioning</span>}
              <span className="chip">client {current.client_id}</span>
            </div>
          )}
          <div className="form-row">
            <label>
              <span>Issuer URL</span>
              <input
                value={issuer}
                placeholder="https://idp.example.com"
                onChange={(e) => setIssuer(e.target.value)}
              />
            </label>
            <label>
              <span>Client ID</span>
              <input value={clientId} onChange={(e) => setClientId(e.target.value)} />
            </label>
          </div>
          <div className="form-row">
            <label>
              <span>Client secret{current ? " (leave blank to keep)" : ""}</span>
              <input
                type="password"
                value={clientSecret}
                onChange={(e) => setClientSecret(e.target.value)}
                placeholder={current ? "***" : "secret"}
              />
            </label>
            <label>
              <span>Default role</span>
              <select value={defaultRole} onChange={(e) => setDefaultRole(e.target.value)}>
                <option value="viewer">viewer</option>
                <option value="member">member</option>
                <option value="reviewer">reviewer</option>
                <option value="admin">admin</option>
              </select>
            </label>
          </div>
          <label>
            <span>Role mapping (JSON: idp-group =&gt; internal role)</span>
            <textarea
              rows={5}
              value={roleMappingText}
              onChange={(e) => setRoleMappingText(e.target.value)}
              placeholder='{"engineers": "admin", "support": "reviewer"}'
            />
          </label>
          <div className="form-row">
            <label className="toggle">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
              />
              <span>Enabled</span>
            </label>
            <label className="toggle">
              <input
                type="checkbox"
                checked={jit}
                onChange={(e) => setJit(e.target.checked)}
              />
              <span>JIT provision new users</span>
            </label>
          </div>
          <button
            type="button"
            className="cta-primary"
            disabled={saving || !principal}
            onClick={() => void save()}
          >
            {saving ? "Saving..." : current ? "Update provider" : "Create provider"}
          </button>
          {error && <p className="error">{error}</p>}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Budgets panel
// ---------------------------------------------------------------------------

function BudgetsPanel() {
  const [budget, setBudget] = useState<BudgetStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchBudgetStatus()
      .then((b) => {
        if (!cancelled) setBudget(b);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : (err as Error).message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return (
      <div className="panel">
        <h3>Budgets</h3>
        <p className="error">{error}</p>
      </div>
    );
  }
  if (!budget) {
    return (
      <div className="panel">
        <p className="muted">Loading budget…</p>
      </div>
    );
  }

  const tone =
    budget.code === "budget_exceeded"
      ? "rose"
      : budget.code === "budget_near_limit"
        ? "amber"
        : "mint";
  const tokenPct = budget.tokens_cap
    ? Math.min(100, Math.round((budget.tokens_used / budget.tokens_cap) * 100))
    : 0;
  const usdPct = budget.usd_cap
    ? Math.min(100, Math.round((budget.usd_used / budget.usd_cap) * 100))
    : 0;

  return (
    <div className="panel">
      <div className="section-eyebrow">
        <h3>LLM budgets (today)</h3>
        <div className="rule" />
        <span>Per-tenant daily caps</span>
      </div>
      <p className="muted">
        Spend resets at UTC midnight. Hitting 100% degrades workflows to the deterministic
        fallback path; the BudgetExceededBanner alerts every active session.
      </p>
      <div className="kpi-strip">
        <div className="kpi">
          <span>Status</span>
          <strong>
            <span className={`status-pill ${tone === "rose" ? "failed" : tone === "amber" ? "waiting" : "completed"}`}>
              {budget.code.replace(/_/g, " ")}
            </span>
          </strong>
        </div>
        <div className="kpi">
          <span>Tokens</span>
          <strong>
            {budget.tokens_used.toLocaleString()} / {budget.tokens_cap.toLocaleString()}
          </strong>
        </div>
        <div className="kpi">
          <span>USD</span>
          <strong>
            ${budget.usd_used.toFixed(2)} / ${budget.usd_cap.toFixed(2)}
          </strong>
        </div>
      </div>
      <div className={`meter ${tone}`} style={{ marginTop: 12 }}>
        <div className="meter-bar">
          <div className="meter-fill" style={{ ["--fill" as never]: `${tokenPct}%` }} />
        </div>
        <div className="meter-foot">
          <span>Tokens used</span>
          <strong>{tokenPct}%</strong>
        </div>
      </div>
      <div className={`meter ${tone}`} style={{ marginTop: 12 }}>
        <div className="meter-bar">
          <div className="meter-fill" style={{ ["--fill" as never]: `${usdPct}%` }} />
        </div>
        <div className="meter-foot">
          <span>USD used</span>
          <strong>{usdPct}%</strong>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Members panel
// ---------------------------------------------------------------------------

function MembersPanel() {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchMembers()
      .then((rows) => {
        if (!cancelled) setMembers(rows);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? `${err.code}: ${err.message}` : (err as Error).message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="panel">
      <div className="section-eyebrow">
        <h3>Members</h3>
        <div className="rule" />
        <span>API key principals (no secrets)</span>
      </div>
      <p className="muted">
        Each row is an active API key — the only durable record of "who can authenticate"
        until a real User table is introduced. To rotate, revoke at the key store and issue a
        new one via the CLI (the hash is never shown here).
      </p>
      {error && <p className="error">{error}</p>}
      {members === null && !error && <p className="muted">Loading…</p>}
      {members && members.length === 0 && (
        <p className="muted">No API keys provisioned yet.</p>
      )}
      {members && members.length > 0 && (
        <div className="dlq-list">
          {members.map((m) => (
            <article
              key={m.id}
              className={`dlq-card status-rail ${m.revoked ? "replayed" : "running"}`}
            >
              <div className="dlq-head">
                <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                  <span className="dlq-runid">{m.principal}</span>
                  <span className={`status-pill ${m.role === "admin" ? "accent" : "neutral"}`}>
                    {m.role}
                  </span>
                  {m.revoked && <span className="status-pill replayed">Revoked</span>}
                </div>
              </div>
              <div className="dlq-meta">
                <span className="chip">{m.label}</span>
                {m.created_at && (
                  <span className="muted">
                    issued {new Date(m.created_at).toLocaleDateString()}
                  </span>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
