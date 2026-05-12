import { useEffect, useState } from "react";
import { BookOpen, Search, Trash2 } from "lucide-react";
import { deleteKnowledge, fetchKnowledge, previewRetrieval, upsertKnowledge } from "../api";
import type { Citation, KnowledgeDocument } from "../types";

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
      <div className="panel">
        <div className="panel-heading">
          <h2>Knowledge documents</h2>
          <span>{documents.length} indexed</span>
        </div>
        {documents.length === 0 && (
          <p className="muted">No documents yet. Add one below to enrich workflow retrieval.</p>
        )}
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
                  <span className="doc-meta-item">updated {relativeTime(doc.updated_at)}</span>
                </div>
                {doc.tags.length > 0 && (
                  <div className="chip-row">
                    {doc.tags.map((tag) => (
                      <span key={tag} className="chip">#{tag}</span>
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
                .map((tag) => tag.trim())
                .filter(Boolean),
              acl_roles: aclRoles
                .split(",")
                .map((role) => role.trim())
                .filter(Boolean),
            });
            setSourceId("");
            setTitle("");
            setBody("");
            setTags("");
            setAclRoles("");
            await refresh();
          } catch (err) {
            setError((err as Error).message);
          } finally {
            setSubmitting(false);
          }
        }}
      >
        <header className="panel-heading">
          <h2>Ingest document</h2>
          <span>
            <BookOpen size={16} /> Embeddings update automatically
          </span>
        </header>

        <div className="section-eyebrow">
          <h3>Metadata</h3>
          <div className="rule" />
          <span>Indexed alongside the body</span>
        </div>
        <div className="form-row">
          <label>
            <span>Source ID</span>
            <input
              value={sourceId}
              required
              onChange={(event) => setSourceId(event.target.value)}
              placeholder="kb-renewal-playbook"
            />
          </label>
          <label>
            <span>Title</span>
            <input value={title} required onChange={(event) => setTitle(event.target.value)} />
          </label>
        </div>

        <div className="section-eyebrow">
          <h3>Body</h3>
          <div className="rule" />
          <span>Retrieved verbatim, chunked, embedded</span>
        </div>
        <label>
          <span>Document body</span>
          <textarea
            value={body}
            rows={7}
            required
            onChange={(event) => setBody(event.target.value)}
          />
        </label>

        <div className="section-eyebrow">
          <h3>Access</h3>
          <div className="rule" />
          <span>Tags and ACLs</span>
        </div>
        <div className="form-row">
          <label>
            <span>Tags (comma separated)</span>
            <input value={tags} onChange={(event) => setTags(event.target.value)} />
          </label>
          <label>
            <span>ACL roles (comma separated)</span>
            <input
              value={aclRoles}
              onChange={(event) => setAclRoles(event.target.value)}
              placeholder="member,admin"
            />
          </label>
        </div>
        <button type="submit" className="cta-primary" disabled={submitting}>
          {submitting ? "Saving..." : "Save document"}
        </button>
      </form>

      <div className="panel">
        <div className="panel-heading">
          <h2>Retrieval preview</h2>
          <span>
            <Search size={16} /> Query your tenant's knowledge
          </span>
        </div>
        <div className="form-row">
          <label style={{ flex: 2 }}>
            <span>Query</span>
            <input value={query} onChange={(event) => setQuery(event.target.value)} />
          </label>
          <label>
            <span>Workflow</span>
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
            <Search size={14} /> Run retrieval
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
                        <span>Relevance</span>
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

      {error && <p className="error">{error}</p>}
    </div>
  );
}
