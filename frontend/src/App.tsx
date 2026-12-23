import { useCallback, useEffect, useState } from "react";

import "./App.css";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  database: string;
}

type HealthState =
  | { kind: "loading" }
  | { kind: "ok"; data: HealthResponse }
  | { kind: "error"; message: string };

interface ClaimSummary {
  id: string;
  claim_number: string;
}

interface DocumentSummary {
  id: string;
  claim_id: string;
  file_name: string;
  file_type: string;
  file_size: number;
  document_type: string;
  processing_status: string;
  ocr_used: boolean;
  classification_confidence: number | null;
  processing_error: string | null;
  uploaded_at: string;
  processed_at: string | null;
}

interface ExtractedField {
  value: string;
  page: number | null;
}

interface Classification {
  document_type: string;
  confidence: number;
  matched_keywords: string[];
  explanation: string;
}

interface ExtractionResponse {
  document_id: string;
  processing_status: string;
  ocr_used: boolean;
  document_type: string;
  classification: Classification | null;
  fields: Record<string, ExtractedField | null>;
  found_fields: string[];
  missing_fields: string[];
  processed_at: string | null;
}

interface TextResponse {
  document_id: string;
  processing_status: string;
  ocr_used: boolean;
  page_count: number;
  full_text: string | null;
  pages: { page: number; text: string }[];
}

interface Page<T> {
  items: T[];
  total: number;
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`);
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }
  return (await response.json()) as T;
}

function readableSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function App() {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });

  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [selectedClaim, setSelectedClaim] = useState("");
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [activeDocument, setActiveDocument] = useState<DocumentSummary | null>(null);
  const [extraction, setExtraction] = useState<ExtractionResponse | null>(null);
  const [text, setText] = useState<TextResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function loadHealth() {
      try {
        const response = await fetch(`${API_BASE_URL}/health`, {
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`request failed with status ${response.status}`);
        }
        const data = (await response.json()) as HealthResponse;
        setHealth({ kind: "ok", data });
      } catch (err) {
        if (controller.signal.aborted) return;
        const message = err instanceof Error ? err.message : "unknown error";
        setHealth({ kind: "error", message });
      }
    }
    void loadHealth();
    return () => controller.abort();
  }, []);

  useEffect(() => {
    getJson<Page<ClaimSummary>>("/api/v1/claims?limit=100")
      .then((page) => {
        setClaims(page.items);
        if (page.items.length > 0) {
          setSelectedClaim((current) => current || page.items[0].id);
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Could not load claims.");
      });
  }, []);

  const loadDocuments = useCallback(async (claimId: string) => {
    try {
      const page = await getJson<Page<DocumentSummary>>(
        `/api/v1/claims/${claimId}/documents?limit=100`,
      );
      setDocuments(page.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load documents.");
    }
  }, []);

  useEffect(() => {
    setActiveDocument(null);
    setExtraction(null);
    setText(null);
    if (selectedClaim) {
      void loadDocuments(selectedClaim);
    } else {
      setDocuments([]);
    }
  }, [selectedClaim, loadDocuments]);

  async function handleUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const input = event.currentTarget.elements.namedItem("file") as HTMLInputElement;
    const file = input?.files?.[0];
    if (!file) {
      setError("Choose a PDF or image file first.");
      return;
    }
    if (!selectedClaim) {
      setError("Select a claim first.");
      return;
    }

    const body = new FormData();
    body.append("file", file);

    setUploading(true);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/claims/${selectedClaim}/documents/upload`,
        { method: "POST", body },
      );
      const payload = (await response.json()) as DocumentSummary & { detail?: string };
      if (!response.ok) {
        throw new Error(payload.detail ?? `Upload failed (${response.status})`);
      }
      if (payload.processing_status === "failed") {
        setNotice(
          `Uploaded, but processing failed: ${payload.processing_error ?? "unknown error"}`,
        );
      } else {
        setNotice(`Uploaded and processed: ${payload.file_name}`);
      }
      input.value = "";
      await loadDocuments(selectedClaim);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function openDocument(document: DocumentSummary) {
    setActiveDocument(document);
    setExtraction(null);
    setText(null);
    try {
      const [extractionData, textData] = await Promise.all([
        getJson<ExtractionResponse>(`/api/v1/documents/${document.id}/extraction`),
        getJson<TextResponse>(`/api/v1/documents/${document.id}/text`),
      ]);
      setExtraction(extractionData);
      setText(textData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load document results.");
    }
  }

  async function handleDelete(document: DocumentSummary) {
    const confirmed = window.confirm(
      `Delete "${document.file_name}"? The document will be archived and hidden from the list.`,
    );
    if (!confirmed) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/documents/${document.id}`,
        { method: "DELETE" },
      );
      if (!response.ok) {
        throw new Error(`Delete failed (${response.status})`);
      }
      if (activeDocument?.id === document.id) {
        setActiveDocument(null);
        setExtraction(null);
        setText(null);
      }
      setNotice(`Deleted: ${document.file_name}`);
      if (selectedClaim) {
        await loadDocuments(selectedClaim);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    }
  }

  return (
    <main className="app">
      <header>
        <h1>CaseFlow AI</h1>
        <p className="tagline">
          AI-powered multi-agent insurance claim processing &amp; intelligence.
        </p>
      </header>

      <section className="card">
        <h2>Document processing</h2>

        <form className="upload-form" onSubmit={handleUpload}>
          <label>
            Claim
            <select
              value={selectedClaim}
              onChange={(event) => setSelectedClaim(event.target.value)}
            >
              <option value="">— select a claim —</option>
              {claims.map((claim) => (
                <option key={claim.id} value={claim.id}>
                  {claim.claim_number}
                </option>
              ))}
            </select>
          </label>

          <label>
            File (PDF, PNG, JPG)
            <input type="file" name="file" accept=".pdf,.png,.jpg,.jpeg" />
          </label>

          <button type="submit" disabled={uploading || !selectedClaim}>
            {uploading ? "Uploading…" : "Upload & process"}
          </button>
        </form>

        {notice && <p className="notice">{notice}</p>}
        {error && <p className="error">{error}</p>}

        <h3>Documents</h3>
        {documents.length === 0 ? (
          <p className="hint">No documents for this claim yet.</p>
        ) : (
          <ul className="doc-list">
            {documents.map((document) => (
              <li key={document.id}>
                <div className="doc-row">
                  <button
                    type="button"
                    className="doc-link"
                    onClick={() => void openDocument(document)}
                  >
                    {document.file_name}
                  </button>
                  <button
                    type="button"
                    className="doc-delete"
                    onClick={() => void handleDelete(document)}
                  >
                    Delete
                  </button>
                </div>
                <span className="doc-meta">
                  {document.document_type} · {document.processing_status} ·{" "}
                  {readableSize(document.file_size)}
                  {document.ocr_used ? " · OCR" : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {activeDocument && (
        <section className="card">
          <h2>Results: {activeDocument.file_name}</h2>

          {extraction && (
            <>
              <p className="hint">
                Type: <strong>{extraction.document_type}</strong>
                {extraction.classification &&
                  ` · confidence ${extraction.classification.confidence}`}
                {extraction.ocr_used && " · OCR used"}
              </p>
              {extraction.classification && (
                <p className="hint">{extraction.classification.explanation}</p>
              )}

              <h3>Structured fields</h3>
              <table className="fields">
                <tbody>
                  {Object.entries(extraction.fields).map(([name, field]) => (
                    <tr key={name}>
                      <th>{name}</th>
                      <td>
                        {field ? (
                          <>
                            {field.value}
                            {field.page != null && (
                              <span className="doc-meta"> (page {field.page})</span>
                            )}
                          </>
                        ) : (
                          <span className="missing">not found</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {extraction.processing_status === "failed" && (
                <p className="error">Processing failed for this document.</p>
              )}
            </>
          )}

          {text && text.full_text && (
            <>
              <h3>Extracted text ({text.page_count} page(s))</h3>
              <pre className="extracted-text">{text.full_text}</pre>
            </>
          )}
          {text && !text.full_text && (
            <p className="hint">No text has been extracted for this document.</p>
          )}
        </section>
      )}

      <section className="card">
        <h2>Backend status</h2>
        {health.kind === "loading" && <p>Checking backend…</p>}
        {health.kind === "error" && (
          <p className="error">Backend unreachable: {health.message}</p>
        )}
        {health.kind === "ok" && (
          <ul>
            <li>Status: {health.data.status}</li>
            <li>Service: {health.data.service}</li>
            <li>Version: {health.data.version}</li>
            <li>Environment: {health.data.environment}</li>
            <li>Database: {health.data.database}</li>
          </ul>
        )}
      </section>

      <p className="hint">
        API base URL: <code>{API_BASE_URL}</code>
      </p>
    </main>
  );
}

export default App;
