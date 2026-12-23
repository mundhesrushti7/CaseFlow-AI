import { useEffect, useState } from "react";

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

function App() {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });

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
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        const message = error instanceof Error ? error.message : "unknown error";
        setHealth({ kind: "error", message });
      }
    }

    void loadHealth();
    return () => controller.abort();
  }, []);

  return (
    <main className="app">
      <header>
        <h1>CaseFlow AI</h1>
        <p className="tagline">
          AI-powered multi-agent insurance claim processing &amp; intelligence.
        </p>
      </header>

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
