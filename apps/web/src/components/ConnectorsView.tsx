import { useEffect, useState } from "react";
import { Cable, Save, ShieldAlert } from "lucide-react";
import { fetchConnectorConfigs, fetchConnectors, upsertConnectorConfig } from "../api";
import type { ConnectorConfig, ConnectorListing } from "../types";

export function ConnectorsView() {
  const [connectors, setConnectors] = useState<ConnectorListing[]>([]);
  const [configs, setConfigs] = useState<ConnectorConfig[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([fetchConnectors(), fetchConnectorConfigs()])
      .then(([listing, cfg]) => {
        setConnectors(listing.connectors);
        setConfigs(cfg);
      })
      .catch((err) => setError((err as Error).message));
  }, []);

  function existingConfig(name: string) {
    return configs.find((cfg) => cfg.connector === name);
  }

  async function save(name: string, enabled: boolean, configJson: string) {
    try {
      const parsed = configJson.trim() ? JSON.parse(configJson) : {};
      const updated = await upsertConnectorConfig({
        connector: name,
        enabled,
        config: parsed,
      });
      setConfigs((prev) => {
        const others = prev.filter((c) => c.connector !== name);
        return [...others, updated];
      });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="connectors-view">
      <div className="panel">
        <div className="panel-heading">
          <h2>Available connectors</h2>
          <span>
            <Cable size={16} /> {connectors.length} integrations
          </span>
        </div>
        <p className="muted">
          Connectors execute tool calls planned by the agent. Toggle and configure them per
          tenant. High-impact connectors require human approval before execution.
        </p>
        <div className="connector-list">
          {connectors.map((connector) => {
            const cfg = existingConfig(connector.name);
            return (
              <ConnectorRow
                key={connector.name}
                connector={connector}
                config={cfg}
                onSave={(enabled, configJson) => save(connector.name, enabled, configJson)}
              />
            );
          })}
        </div>
      </div>
      {error && <p className="error">{error}</p>}
    </div>
  );
}

function ConnectorRow({
  connector,
  config,
  onSave,
}: {
  connector: ConnectorListing;
  config?: ConnectorConfig;
  onSave: (enabled: boolean, configJson: string) => void;
}) {
  const [enabled, setEnabled] = useState(config?.enabled ?? true);
  const [json, setJson] = useState(
    config ? JSON.stringify(config.config, null, 2) : "{}",
  );
  const [dirty, setDirty] = useState(false);

  return (
    <article className="connector">
      <div className="connector-head">
        <div className="connector-id">
          <span className="connector-name">{connector.name}</span>
          <div className="chip-row">
            <span className="chip">tool plane</span>
            {connector.requires_approval && (
              <span className="status-pill warning">
                <ShieldAlert size={12} /> Approval required
              </span>
            )}
            {config && (
              <span className={`status-pill ${config.enabled ? "running" : "neutral"}`}>
                {config.enabled ? "Active" : "Inactive"}
              </span>
            )}
          </div>
        </div>
        <label className={`switch ${enabled ? "is-on" : ""}`}>
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => {
              setEnabled(event.target.checked);
              setDirty(true);
            }}
          />
          <span className="off">Off</span>
          <span className="on">On</span>
        </label>
      </div>
      <label>
        <span>Configuration (JSON)</span>
        <textarea
          className="code-surface"
          rows={4}
          value={json}
          onChange={(event) => {
            setJson(event.target.value);
            setDirty(true);
          }}
        />
      </label>
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button
          type="button"
          onClick={() => {
            onSave(enabled, json);
            setDirty(false);
          }}
          disabled={!dirty}
        >
          <Save size={14} /> {dirty ? "Save changes" : "Saved"}
        </button>
      </div>
    </article>
  );
}
