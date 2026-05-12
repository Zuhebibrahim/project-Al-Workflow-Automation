import { useEffect, useState } from "react";
import { BookOpen, Search, Trash2 } from "lucide-react";
import { deleteKnowledge, fetchKnowledge, previewRetrieval, upsertKnowledge } from "../api";
import type { Citation, KnowledgeDocument } from "../types";

type KTab = "library" | "ingest" | "search";

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const diff = Math.max(0, now - then);
  const minutes = Math.floor(diff / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString();
}

export function KnowledgeManager() {
  const [tab, setTab] = useState<KTab>("library");
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [sourceId, setSourceId] = useState("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [tags, setTags] = useState("");
  const [aclRoles, setAclRoles] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [query, setQuery] = useState("");
  const [previewType, setPreviewType] = useState("ticket_triage");
  const [previewResults, setPreviewResults] = useState<Citation[] | null>(null);

  async function refresh() {
    try {
      const docs = await fetchKnowledge();
      setDocuments(docs);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  return (
    <div className="knowledge-view">
      <div className="knowledge-subnav" role="tablist" aria-label="Knowledge">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "library"}
          className={`tab ${tab === "library" ? "active" : ""}`}
          onClick={() => setTab("library")}
        >
          <BookOpen size={14} />
          <span>Library</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "ingest"}
          className={`tab ${tab === "ingest" ? "active" : ""}`}
          onClick={() => setTab("ingest")}
        >
          <span>Add</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "search"}
          className={`tab ${tab === "search" ? "active" : ""}`}
          onClick={() => setTab("search")}
        >
          <Search size={14} />
          <span>Search</span>
        </button>
      </div>

      {tab === "library" && (
        <div className="panel">
          <div className="panel-heading">
            <h2>Library</h2>
            <span>{documents.length}</span>
          </div>
          {documents.length === 0 && <p className="muted">Empty.</p>}
          <div className="document-list">
            {documents.map((doc) => (
              <article key={doc.id} className="document">
                <div>
                  <span className="doc-title">{doc.title}</span>
                  <div className="doc-meta">
                    <span className="doc-meta-item">
                      <code>{doc.source_id}</code>
                    </span>
                    <span className="doc-meta-item">{doc.source_system}</span>
                    <span className="doc-meta-item">{relativeTime(doc.updated_at)}</span>
                  </div>
                  {doc.tags.length > 0 && (
                    <div className="chip-row">
                      {doc.tags.map((t) => (
                        <span key={t} className="chip">
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <button
                  className="ghost"
                  onClick={async () => {
                    try {
                      await deleteKnowledge(doc.source_id);
                      await refresh();
                    } catch (err) {
                      setError((err as Error).message);
                    }
                  }}
                >
                  <Trash2 size={14} /> Remove
                </button>
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === "ingest" && (
        <form
          className="panel"
          onSubmit={async (event) => {
            event.preventDefault();
            setSubmitting(true);
            setError(null);
            try {
              await upsertKnowledge({
                source_id: sourceId,
                title,
                body,
                source_system: "manual",
                tags: tags
                  .split(",")
                  .map((t) => t.trim())
                  .filter(Boolean),
                acl_roles: aclRoles
                  .split(",")
                  .map((r) => r.trim())
                  .filter(Boolean),
              });
              setSourceId("");
              setTitle("");
              setBody("");
              setTags("");
              setAclRoles("");
              await refresh();
              setTab("library");
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setSubmitting(false);
            }
          }}
        >
          <header className="panel-heading">
            <h2>Add</h2>
            <span>Embeddings update on save</span>
          </header>

          <div className="form-row">
            <label>
              <span>Source ID</span>
              <input
                value={sourceId}
                required
                onChange={(event) => setSourceId(event.target.value)}
                placeholder="kb_renewal_playbook"
              />
            </label>
            <label>
              <span>Title</span>
              <input value={title} required onChange={(event) => setTitle(event.target.value)} />
            </label>
          </div>

          <label>
            <span>Body</span>
            <textarea value={body} rows={7} required onChange={(event) => setBody(event.target.value)} />
          </label>

          <div className="form-row">
            <label>
              <span>Tags</span>
              <input value={tags} onChange={(event) => setTags(event.target.value)} placeholder="a, b" />
            </label>
            <label>
              <span>ACL roles</span>
              <input
                value={aclRoles}
                onChange={(event) => setAclRoles(event.target.value)}
                placeholder="member, admin"
              />
            </label>
          </div>
          <button type="submit" className="cta-primary" disabled={submitting}>
            {submitting ? "Saving..." : "Save"}
          </button>
        </form>
      )}

      {tab === "search" && (
        <div className="panel">
          <div className="panel-heading">
            <h2>Search</h2>
            <span>Preview retrieval</span>
          </div>
          <div className="form-row">
            <label style={{ flex: 2 }}>
              <span>Query</span>
              <input value={query} onChange={(event) => setQuery(event.target.value)} />
            </label>
            <label>
              <span>Type</span>
              <select value={previewType} onChange={(event) => setPreviewType(event.target.value)}>
                <option value="ticket_triage">Ticket triage</option>
                <option value="document_analysis">Document analysis</option>
                <option value="reporting">Reporting</option>
                <option value="approval">Approval</option>
              </select>
            </label>
            <button
              type="button"
              onClick={async () => {
                try {
                  const result = await previewRetrieval(query, previewType);
                  setPreviewResults(result.citations);
                } catch (err) {
                  setError((err as Error).message);
                }
              }}
            >
              <Search size={14} /> Run
            </button>
          </div>
          {previewResults && (
            <div className="citation-list">
              {previewResults.length === 0 && <p className="muted">No matches.</p>}
              {previewResults.map((citation) => {
                const score = Math.round(citation.score * 100);
                const color = score >= 70 ? "mint" : score >= 45 ? "amber" : "rose";
                const clamped = Math.max(0, Math.min(100, score));
                return (
                  <div key={citation.source_id} className="citation">
                    <strong>{citation.title}</strong>
                    <p>{citation.excerpt}</p>
                    <div className="citation-foot">
                      <div className={`meter ${color}`} style={{ width: "70%" }}>
                        <div className="meter-bar">
                          <div
                            className="meter-fill"
                            style={{ ["--fill" as never]: `${clamped}%` }}
                          />
                        </div>
                        <div className="meter-foot">
                          <span>Match</span>
                          <strong>{clamped}%</strong>
                        </div>
                      </div>
                      {citation.stale && <span className="chip amber">stale</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {error && <p className="error">{error}</p>}
    </div>
  );
}
