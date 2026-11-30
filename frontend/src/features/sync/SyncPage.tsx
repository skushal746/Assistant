import { useEffect, useState } from "react";
import { api, ApiError } from "../../shared/api";
import type { SyncStatus } from "../../shared/types";

export function SyncPage() {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function load() {
    api.syncStatus().then(setStatus).catch(() => setError("Could not load sync status."));
  }

  useEffect(load, []);

  async function resync() {
    setBusy(true);
    setError(null);
    try {
      const result = await api.resync();
      setMessage(Object.entries(result).map(([k, v]) => `${k}: ${v}`).join(", "));
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Resync failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h2>Vector index sync</h2>
      <p>
        Every listing change is written to MySQL first, then to the vector index. Rows marked <b>failed</b> are
        retried by resync.
      </p>
      {status && (
        <div className="stats">
          <div className="stat"><strong>{status.synced}</strong>synced</div>
          <div className="stat"><strong>{status.pending}</strong>pending</div>
          <div className="stat"><strong>{status.failed}</strong>failed</div>
          <div className="stat"><strong>{status.vector_index_count}</strong>indexed vectors</div>
        </div>
      )}
      <button className="primary" onClick={resync} disabled={busy}>
        {busy ? "Resyncing…" : "Resync all listings"}
      </button>
      {message && <p className="muted">Result: {message}</p>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
