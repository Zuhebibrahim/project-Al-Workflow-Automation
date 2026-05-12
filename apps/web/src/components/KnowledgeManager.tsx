import { useEffect, useState } from "react";
import { BookOpen, Trash2 } from "lucide-react";
import { deleteKnowledge, fetchKnowledge, previewRetrieval, upsertKnowledge } from "../api";
import type { Citation, KnowledgeDocument } from "../types";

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
            <div key={doc.id} className="document">
              <div>
                <strong>{doc.title}</strong>
                <p className="muted">
                  {doc.source_id} · {doc.source_system} · updated{" "}
                  {new Date(doc.updated_at).toLocaleString()}
                </p>
                {doc.tags.length > 0 && (
                  <small>{doc.tags.map((tag) => `#${tag}`).join(" ")}</small>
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
            </div>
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
        <div className="panel-heading">
          <h2>Ingest document</h2>
          <span>
            <BookOpen size={16} /> Embeddings update automatically
          </span>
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
        <label>
          <span>Body</span>
          <textarea
            value={body}
            rows={6}
            required
            onChange={(event) => setBody(event.target.value)}
          />
        </label>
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
        <button type="submit" disabled={submitting}>
          {submitting ? "Saving..." : "Save document"}
        </button>
      </form>

      <div className="panel">
        <div className="panel-heading">
          <h2>Retrieval preview</h2>
          <span>Try a query against your tenant's knowledge</span>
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
            Run retrieval
          </button>
        </div>
        {previewResults && (
          <div className="citation-list">
            {previewResults.length === 0 && <p className="muted">No matches.</p>}
            {previewResults.map((citation) => (
              <div key={citation.source_id} className="citation">
                <strong>{citation.title}</strong>
                <p>{citation.excerpt}</p>
                <small>Score {(citation.score * 100).toFixed(0)}%</small>
              </div>
            ))}
          </div>
        )}
      </div>

      {error && <p className="error">{error}</p>}
    </div>
  );
}
