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

  return (
    <div className="connector">
      <div className="connector-head">
        <div>
          <strong>{connector.name}</strong>
          {connector.requires_approval && (
            <small className="warning">
              <ShieldAlert size={12} /> Human approval required
            </small>
          )}
        </div>
        <label className="toggle">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
          />
          <span>{enabled ? "Enabled" : "Disabled"}</span>
        </label>
      </div>
      <label>
        <span>Configuration (JSON)</span>
        <textarea rows={4} value={json} onChange={(event) => setJson(event.target.value)} />
      </label>
      <button type="button" onClick={() => onSave(enabled, json)}>
        <Save size={14} /> Save
      </button>
    </div>
  );
}
