import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { BlockersPanel } from "./components/BlockersPanel";
import { Flamegraph } from "./components/Flamegraph";
import { parseBlockerJsonl, type ParsedBlockerLog } from "./lib/blockers";
import { buildFlameTree, parseFoldedText, type ParsedFoldedProfile } from "./lib/folded";

interface BuiltinSample {
  id: string;
  label: string;
  url: string;
  sourcePath: string;
}

const BUILTIN_SAMPLES: BuiltinSample[] = [
  {
    id: "day8",
    label: "day8-raw.folded (sync/block)",
    url: "/samples/day8-raw.folded",
    sourcePath: "benchmarks/results/day8-raw.folded",
  },
  {
    id: "day11-async",
    label: "day11-async.folded (async tasks)",
    url: "/samples/day11-async.folded",
    sourcePath: "benchmarks/results/day11-async.folded",
  },
];

const DEFAULT_BLOCKERS_URL = "/samples/mid-review-blockers-20ms.jsonl";
const DEFAULT_BLOCKERS_LABEL = "benchmarks/results/mid-review-blockers-20ms.jsonl";

type Theme = "dark" | "light";

function getInitialTheme(): Theme {
  if (typeof window === "undefined") {
    return "dark";
  }
  try {
    const saved = window.localStorage.getItem("tachyonpulse-theme");
    if (saved === "light" || saved === "dark") {
      return saved;
    }
  } catch {
    // Ignore storage access errors in restricted environments.
  }
  return "dark";
}

export function App() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [selectedSampleId, setSelectedSampleId] = useState<string>(BUILTIN_SAMPLES[0].id);
  const [profile, setProfile] = useState<ParsedFoldedProfile | null>(null);
  const [sourceName, setSourceName] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [hideThreadRoots, setHideThreadRoots] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const [blockerLog, setBlockerLog] = useState<ParsedBlockerLog | null>(null);
  const [blockerSource, setBlockerSource] = useState<string>("");
  const [blockerLoading, setBlockerLoading] = useState<boolean>(false);
  const [blockerError, setBlockerError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("tachyonpulse-theme", theme);
    } catch {
      // Ignore storage access errors.
    }
  }, [theme]);

  const loadFoldedText = useCallback((text: string, label: string) => {
    const parsed = parseFoldedText(text);
    if (parsed.entries.length === 0) {
      setProfile(null);
      setSourceName(label);
      setError(
        `No valid folded-stack entries found in "${label}"` +
          (parsed.skippedLines > 0 ? ` (${parsed.skippedLines} malformed lines skipped).` : "."),
      );
      return;
    }
    setError(null);
    setProfile(parsed);
    setSourceName(label);
  }, []);

  const handleLoadSample = useCallback(
    async (sampleId: string) => {
      const sample = BUILTIN_SAMPLES.find((s) => s.id === sampleId) ?? BUILTIN_SAMPLES[0];
      setSelectedSampleId(sample.id);
      setLoading(true);
      setError(null);
      try {
        const response = await fetch(sample.url);
        if (!response.ok) {
          throw new Error(`HTTP ${response.status} loading ${sample.url}`);
        }
        const text = await response.text();
        loadFoldedText(text, sample.sourcePath);
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        setProfile(null);
        setError(`Failed to load built-in sample: ${message}`);
      } finally {
        setLoading(false);
      }
    },
    [loadFoldedText],
  );

  const handleLoadBlockersSample = useCallback(async () => {
    setBlockerLoading(true);
    setBlockerError(null);
    try {
      const response = await fetch(DEFAULT_BLOCKERS_URL);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status} loading ${DEFAULT_BLOCKERS_URL}`);
      }
      const text = await response.text();
      setBlockerLog(parseBlockerJsonl(text));
      setBlockerSource(DEFAULT_BLOCKERS_LABEL);
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setBlockerLog(null);
      setBlockerError(`Failed to load blocker events: ${message}`);
    } finally {
      setBlockerLoading(false);
    }
  }, []);

  useEffect(() => {
    void handleLoadSample(BUILTIN_SAMPLES[0].id);
    void handleLoadBlockersSample();
  }, [handleLoadSample, handleLoadBlockersSample]);

  const handleFile = useCallback(
    async (file: File) => {
      setLoading(true);
      setError(null);
      try {
        const text = await file.text();
        loadFoldedText(text, file.name);
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        setProfile(null);
        setError(`Failed to read "${file.name}": ${message}`);
      } finally {
        setLoading(false);
      }
    },
    [loadFoldedText],
  );

  const handleBlockerFile = useCallback(async (file: File) => {
    setBlockerLoading(true);
    setBlockerError(null);
    try {
      const text = await file.text();
      setBlockerLog(parseBlockerJsonl(text));
      setBlockerSource(file.name);
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setBlockerLog(null);
      setBlockerError(`Failed to read "${file.name}": ${message}`);
    } finally {
      setBlockerLoading(false);
    }
  }, []);

  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setIsDragging(false);
      const file = event.dataTransfer.files?.[0];
      if (!file) {
        return;
      }
      void handleFile(file);
    },
    [handleFile],
  );

  const tree = useMemo(() => {
    if (!profile) {
      return null;
    }
    return buildFlameTree(profile, {
      hideThreadRoots,
      rootLabel: "all",
    });
  }, [profile, hideThreadRoots]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-block">
          <div className="brand-row">
            <h1 className="app-title">TachyonPulse</h1>
            {sourceName && (
              <span className="loaded-file-pill" title={sourceName}>
                {sourceName}
              </span>
            )}
          </div>
          <p className="app-subtitle">
            Static folded-stack flamegraph and event-loop blocker viewer. All parsing runs locally.
          </p>
        </div>

        <div className="header-actions">
          <input
            ref={fileInputRef}
            id="folded-file-input"
            type="file"
            accept=".folded,.txt"
            className="file-input-hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) {
                void handleFile(file);
              }
              event.target.value = "";
            }}
          />
          <button
            type="button"
            className="btn"
            onClick={() => fileInputRef.current?.click()}
            disabled={loading}
          >
            Open .folded
          </button>
          <button
            type="button"
            className="btn"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            aria-pressed={theme === "light"}
          >
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </button>
        </div>
      </header>

      <section className="summary-grid" aria-label="Profile summary">
        <div className="summary-card">
          <div className="summary-label">Total samples</div>
          <div className="summary-value">
            {profile ? profile.totalSamples.toLocaleString() : "—"}
          </div>
        </div>
        <div className="summary-card">
          <div className="summary-label">Unique functions</div>
          <div className="summary-value">
            {profile ? profile.uniqueFunctions.toLocaleString() : "—"}
          </div>
        </div>
        <div className="summary-card">
          <div className="summary-label">Threads</div>
          <div className="summary-value">
            {profile ? profile.threadCount.toLocaleString() : "—"}
          </div>
        </div>
        <div className="summary-card">
          <div className="summary-label">Async tasks</div>
          <div className="summary-value summary-value-accent">
            {profile ? (profile.hasAsyncFrames ? `${profile.asyncTaskCount} present` : "0 (sync)") : "—"}
          </div>
        </div>
        <div className="summary-card">
          <div className="summary-label">Skipped lines</div>
          <div
            className={
              profile && profile.skippedLines > 0
                ? "summary-value summary-value-danger"
                : "summary-value"
            }
          >
            {profile ? profile.skippedLines.toLocaleString() : "—"}
          </div>
        </div>
      </section>

      <section className="toolbar" aria-label="Flamegraph controls">
        <div className="toolbar-group">
          <label className="control-label" htmlFor="sample-selector">
            Sample
          </label>
          <select
            id="sample-selector"
            className="select-input"
            value={selectedSampleId}
            onChange={(event) => void handleLoadSample(event.target.value)}
            disabled={loading}
          >
            {BUILTIN_SAMPLES.map((sample) => (
              <option key={sample.id} value={sample.id}>
                {sample.label}
              </option>
            ))}
          </select>

          <label className="control-label" htmlFor="frame-search">
            Filter
          </label>
          <input
            id="frame-search"
            type="search"
            className="search-input"
            placeholder="e.g. _cpu_burn or Task-1"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            disabled={!profile}
          />
          {searchQuery && (
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => setSearchQuery("")}
            >
              Clear
            </button>
          )}
        </div>

        <div className="toolbar-group">
          <label className="toggle-label">
            <input
              type="checkbox"
              checked={hideThreadRoots}
              onChange={(event) => setHideThreadRoots(event.target.checked)}
              disabled={!profile || !profile.hasThreadRoots}
            />
            Hide thread roots (tid:NNN)
          </label>
        </div>
      </section>

      {error && (
        <div className="notice-error" role="alert">
          {error}
        </div>
      )}

      {profile && profile.skippedLines > 0 && (
        <div className="notice-warn" role="status">
          Skipped {profile.skippedLines} malformed or count-only{" "}
          {profile.skippedLines === 1 ? "line" : "lines"} while parsing {sourceName}.
        </div>
      )}

      <div className="legend-bar">
        <div className="legend" aria-label="Frame color legend">
          <span className="legend-item">
            <span className="legend-swatch swatch-sync" aria-hidden="true" />
            Sync frame
          </span>
          <span className="legend-item">
            <span className="legend-swatch swatch-async" aria-hidden="true" />
            Async task (&lt;task&gt;:Task-N:0)
          </span>
          <span className="legend-item">
            <span className="legend-swatch swatch-thread" aria-hidden="true" />
            Thread root (tid:NNN)
          </span>
          <span className="legend-item">
            <span className="legend-swatch swatch-match" aria-hidden="true" />
            Search match
          </span>
        </div>
        <span className="hint-text">Drop any .folded file onto the panel to inspect it.</span>
      </div>

      {profile && tree ? (
        <main
          className={isDragging ? "flamegraph-panel flamegraph-panel-drag" : "flamegraph-panel"}
          onDragOver={(event) => {
            event.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
        >
          <Flamegraph root={tree} searchQuery={searchQuery} />
        </main>
      ) : (
        <main
          className={isDragging ? "dropzone dropzone-active" : "dropzone"}
          onDragOver={(event) => {
            event.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
        >
          <p className="dropzone-heading">
            {loading ? "Loading folded-stack profile..." : "No profile loaded"}
          </p>
          <p className="dropzone-body">
            Drop a <code>.folded</code> file here, open one from disk, or choose a bundled sample
            above.
          </p>
          <div className="toolbar-group" style={{ justifyContent: "center" }}>
            <button
              type="button"
              className="btn"
              onClick={() => fileInputRef.current?.click()}
              disabled={loading}
            >
              Choose .folded file
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void handleLoadSample(selectedSampleId)}
              disabled={loading}
            >
              Load sample
            </button>
          </div>
        </main>
      )}

      <BlockersPanel
        log={blockerLog}
        sourceName={blockerSource}
        loading={blockerLoading}
        error={blockerError}
        onLoadSample={() => void handleLoadBlockersSample()}
        onOpenFile={(file) => void handleBlockerFile(file)}
      />

      <footer className="app-footer">
        <span>
          Bundled samples: <code>day8-raw.folded</code>, <code>day11-async.folded</code>,{" "}
          <code>mid-review-blockers-20ms.jsonl</code>.
        </span>
        <span>Zero runtime CDN dependencies. Static local view only.</span>
      </footer>
    </div>
  );
}

export default App;
