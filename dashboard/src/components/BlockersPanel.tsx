import { useMemo, useRef, useState } from "react";
import {
  formatSourceLocation,
  formatTimestamp,
  sortBlockerEvents,
  type DurationSortDirection,
  type ParsedBlockerLog,
} from "../lib/blockers";

export interface BlockersPanelProps {
  log: ParsedBlockerLog | null;
  sourceName: string;
  loading: boolean;
  error: string | null;
  onLoadSample: () => void;
  onOpenFile: (file: File) => void;
}

export function BlockersPanel({
  log,
  sourceName,
  loading,
  error,
  onLoadSample,
  onOpenFile,
}: BlockersPanelProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [sortDir, setSortDir] = useState<DurationSortDirection>("desc");

  const sortedEvents = useMemo(() => {
    if (!log) {
      return [];
    }
    return sortBlockerEvents(log.events, sortDir);
  }, [log, sortDir]);

  const toggleSort = () => {
    setSortDir((prev) => (prev === "desc" ? "asc" : "desc"));
  };

  return (
    <section className="blockers-panel" aria-labelledby="blockers-heading">
      <div className="panel-header">
        <div>
          <h2 id="blockers-heading" className="panel-title">
            Event-loop blocker events
          </h2>
          <p className="panel-subtitle">
            Source: <code>{sourceName || "none loaded"}</code>
          </p>
        </div>

        <div className="toolbar-group">
          <input
            ref={fileInputRef}
            id="blocker-file-input"
            type="file"
            accept=".jsonl,.json,.txt"
            className="file-input-hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) {
                onOpenFile(file);
              }
              event.target.value = "";
            }}
          />
          <button
            type="button"
            className="btn btn-compact"
            onClick={() => fileInputRef.current?.click()}
            disabled={loading}
          >
            Open .jsonl
          </button>
          <button
            type="button"
            className="btn btn-compact"
            onClick={onLoadSample}
            disabled={loading}
          >
            {loading ? "Loading..." : "Load real blockers"}
          </button>
        </div>
      </div>

      {error && (
        <div className="notice-error" role="alert">
          {error}
        </div>
      )}

      {log && log.skippedLines > 0 && (
        <div className="notice-warn" role="status">
          Skipped {log.skippedLines} malformed{" "}
          {log.skippedLines === 1 ? "line" : "lines"} while parsing {sourceName}.
        </div>
      )}

      {log && (
        <div className="blocker-stats" aria-label="Blocker summary">
          <span>
            Events: <span className="blocker-stat-value">{log.events.length}</span>
          </span>
          <span>
            Max duration:{" "}
            <span className="blocker-stat-value">
              {log.events.length > 0 ? `${log.maxDurationMs.toFixed(3)} ms` : "—"}
            </span>
          </span>
          <span>
            Skipped lines: <span className="blocker-stat-value">{log.skippedLines}</span>
          </span>
        </div>
      )}

      {!log && !loading && !error && (
        <div className="empty-inline">
          No blocker JSONL loaded. Open a local <code>.jsonl</code> file or load the bundled real
          capture.
        </div>
      )}

      {log && log.events.length === 0 && (
        <div className="empty-inline">
          No blocker events recorded in <code>{sourceName}</code>.
        </div>
      )}

      {log && log.events.length > 0 && (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col" aria-sort={sortDir === "desc" ? "descending" : "ascending"}>
                  <button
                    type="button"
                    className="sort-btn"
                    onClick={toggleSort}
                    aria-label={`Sort by duration (${sortDir === "desc" ? "currently descending" : "currently ascending"})`}
                  >
                    <span>Duration (ms)</span>
                    <span aria-hidden="true">{sortDir === "desc" ? "↓" : "↑"}</span>
                  </button>
                </th>
                <th scope="col">Callback</th>
                <th scope="col">Source</th>
                <th scope="col">Timestamp (UTC)</th>
                <th scope="col">Thread</th>
              </tr>
            </thead>
            <tbody>
              {sortedEvents.map((ev, idx) => (
                <tr key={`${ev.timestamp}-${ev.thread_id}-${idx}`}>
                  <td className="mono-cell duration-cell">{ev.duration_ms.toFixed(3)}</td>
                  <td className="callback-cell">{ev.callback}</td>
                  <td className="source-cell" title={ev.source_file ?? undefined}>
                    {formatSourceLocation(ev.source_file, ev.source_line)}
                  </td>
                  <td className="mono-cell">{formatTimestamp(ev.timestamp)}</td>
                  <td className="mono-cell">{ev.thread_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
