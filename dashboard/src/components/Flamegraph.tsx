import { useEffect, useMemo, useRef, useState } from "react";
import { hierarchy, partition, type HierarchyRectangularNode } from "d3-hierarchy";
import { hashFrameName, type FlameNode } from "../lib/folded";

export interface FlamegraphProps {
  root: FlameNode;
  searchQuery: string;
}

interface TooltipState {
  node: FlameNode;
  x: number;
  y: number;
}

const ROW_HEIGHT = 25;
const CHAR_WIDTH_PX = 6.7;
const MIN_LABEL_WIDTH_PX = 36;
const DEFAULT_WIDTH_PX = 1120;

const SYNC_COLORS = [
  "var(--frame-sync-1)",
  "var(--frame-sync-2)",
  "var(--frame-sync-3)",
  "var(--frame-sync-4)",
  "var(--frame-sync-5)",
  "var(--frame-sync-6)",
];

const ASYNC_COLORS = [
  "var(--frame-async-1)",
  "var(--frame-async-2)",
  "var(--frame-async-3)",
];

function getNodeFill(node: FlameNode, isMatch: boolean): string {
  if (isMatch) {
    return "var(--match-fill)";
  }
  if (node.kind === "root") {
    return "var(--frame-root)";
  }
  if (node.kind === "thread") {
    return "var(--frame-thread)";
  }
  if (node.kind === "async") {
    return ASYNC_COLORS[hashFrameName(node.name) % ASYNC_COLORS.length];
  }
  return SYNC_COLORS[hashFrameName(node.name) % SYNC_COLORS.length];
}

function getNodeTextFill(node: FlameNode, isMatch: boolean): string {
  if (isMatch) {
    return "var(--frame-text-dark)";
  }
  if (node.kind === "root") {
    return "var(--frame-root-text)";
  }
  return "var(--frame-text-light)";
}

function truncateLabel(label: string, widthPx: number): string {
  if (widthPx < MIN_LABEL_WIDTH_PX) {
    return "";
  }
  const maxChars = Math.floor((widthPx - 10) / CHAR_WIDTH_PX);
  if (maxChars <= 1) {
    return "";
  }
  if (label.length <= maxChars) {
    return label;
  }
  return `${label.slice(0, Math.max(1, maxChars - 1))}…`;
}

function matchesSearch(node: FlameNode, normalizedQuery: string): boolean {
  if (!normalizedQuery) {
    return false;
  }
  return (
    node.name.toLowerCase().includes(normalizedQuery) ||
    node.raw.toLowerCase().includes(normalizedQuery) ||
    (node.file !== null && node.file.toLowerCase().includes(normalizedQuery))
  );
}

function findNodeById(node: FlameNode, targetId: string): FlameNode | null {
  if (node.id === targetId) {
    return node;
  }
  for (const child of node.children) {
    const found = findNodeById(child, targetId);
    if (found) {
      return found;
    }
  }
  return null;
}

export function Flamegraph({ root, searchQuery }: FlamegraphProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [width, setWidth] = useState<number>(DEFAULT_WIDTH_PX);
  const [zoomId, setZoomId] = useState<string | null>(null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  useEffect(() => {
    setZoomId(null);
    setTooltip(null);
  }, [root]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof ResizeObserver === "undefined") {
      return;
    }
    const updateWidth = () => {
      const next = Math.floor(el.clientWidth);
      if (next > 0) {
        setWidth(next);
      }
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (zoomId === null) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setZoomId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [zoomId]);

  const activeRoot = useMemo(() => {
    if (!zoomId) {
      return root;
    }
    return findNodeById(root, zoomId) ?? root;
  }, [root, zoomId]);

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const { nodes, svgHeight, matchCount, matchedSamples } = useMemo(() => {
    const h = hierarchy<FlameNode>(activeRoot).sum((d) =>
      d.children.length === 0 ? d.value : d.self,
    );
    h.sort((a, b) => (b.value ?? 0) - (a.value ?? 0) || a.data.name.localeCompare(b.data.name));

    const maxDepth = h.height;
    const computedHeight = Math.max(ROW_HEIGHT, (maxDepth + 1) * ROW_HEIGHT);
    const layout = partition<FlameNode>().size([width, computedHeight]).padding(1);
    const laidOut = layout(h);
    const descendants = laidOut.descendants();

    let count = 0;
    let samples = 0;
    for (const node of descendants) {
      if (matchesSearch(node.data, normalizedQuery)) {
        count += 1;
        samples += node.data.self;
      }
    }

    return {
      nodes: descendants,
      svgHeight: computedHeight,
      matchCount: count,
      matchedSamples: samples,
    };
  }, [activeRoot, width, normalizedQuery]);

  const totalSamples = root.value || 1;
  const activeSamples = activeRoot.value || 1;
  const isZoomed = activeRoot.id !== root.id;

  const handleSelectNode = (node: HierarchyRectangularNode<FlameNode>) => {
    if (node.data.id === activeRoot.id) {
      setZoomId(null);
    } else {
      setZoomId(node.data.id);
    }
    setTooltip(null);
  };

  const handleMoveFocus = (currentEl: SVGGElement, delta: number) => {
    const svg = svgRef.current;
    if (!svg) {
      return;
    }
    const items = Array.from(svg.querySelectorAll<SVGGElement>("g.flame-node"));
    const idx = items.indexOf(currentEl);
    if (idx === -1) {
      return;
    }
    const nextIdx = Math.max(0, Math.min(items.length - 1, idx + delta));
    items[nextIdx]?.focus();
  };

  if (root.value === 0) {
    return <div className="empty-inline">No stack samples available to render.</div>;
  }

  return (
    <div className="flamegraph-container">
      <div className="zoom-bar">
        <div>
          {isZoomed ? (
            <span>
              Zoomed into <span className="zoom-frame-name">{activeRoot.name}</span>{" "}
              ({activeRoot.value.toLocaleString()} samples,{" "}
              {((activeRoot.value / totalSamples) * 100).toFixed(1)}% of total)
            </span>
          ) : (
            <span>
              Click a frame or press Enter to zoom. Arrow keys move focus; Escape resets zoom.
            </span>
          )}
        </div>
        <div className="toolbar-group">
          {normalizedQuery && (
            <span>
              {matchCount} matching {matchCount === 1 ? "frame" : "frames"} ({matchedSamples} self
              samples)
            </span>
          )}
          <button
            type="button"
            className="btn btn-compact"
            disabled={!isZoomed}
            onClick={() => setZoomId(null)}
          >
            Reset zoom
          </button>
        </div>
      </div>

      <div ref={containerRef} className="flamegraph-scroll">
        <svg
          ref={svgRef}
          className="flamegraph-svg"
          viewBox={`0 0 ${width} ${svgHeight}`}
          width={width}
          height={svgHeight}
          role="img"
          aria-label={`Flamegraph with ${root.value} total samples`}
        >
          {nodes.map((d) => {
            const boxW = Math.max(0, d.x1 - d.x0);
            const boxH = Math.max(1, d.y1 - d.y0);
            if (boxW < 0.75) {
              return null;
            }
            const isMatch = matchesSearch(d.data, normalizedQuery);
            const fill = getNodeFill(d.data, isMatch);
            const textFill = getNodeTextFill(d.data, isMatch);
            const label = truncateLabel(d.data.name, boxW);
            const pct = ((d.data.value / totalSamples) * 100).toFixed(1);
            const ariaText = `${d.data.name}, ${d.data.kind} frame, ${d.data.value} samples (${pct}%)`;

            return (
              <g
                key={d.data.id}
                className="flame-node"
                transform={`translate(${d.x0},${d.y0})`}
                role="button"
                tabIndex={0}
                aria-label={ariaText}
                onClick={() => handleSelectNode(d)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    handleSelectNode(d);
                  } else if (event.key === "ArrowRight" || event.key === "ArrowDown") {
                    event.preventDefault();
                    handleMoveFocus(event.currentTarget, 1);
                  } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
                    event.preventDefault();
                    handleMoveFocus(event.currentTarget, -1);
                  } else if (event.key === "Escape" && isZoomed) {
                    event.preventDefault();
                    setZoomId(null);
                  }
                }}
                onMouseMove={(event) => {
                  setTooltip({
                    node: d.data,
                    x: event.clientX,
                    y: event.clientY,
                  });
                }}
                onMouseLeave={() => setTooltip(null)}
                onFocus={(event) => {
                  const rect = event.currentTarget.getBoundingClientRect();
                  setTooltip({
                    node: d.data,
                    x: rect.left,
                    y: rect.bottom,
                  });
                }}
                onBlur={() => setTooltip(null)}
              >
                <rect
                  className={isMatch ? "flame-rect flame-rect-matched" : "flame-rect"}
                  width={boxW}
                  height={boxH}
                  rx={2}
                  fill={fill}
                  opacity={normalizedQuery && !isMatch ? 0.28 : 1}
                />
                {label && (
                  <text
                    className="flame-label"
                    x={5}
                    y={boxH / 2 + 4}
                    fill={textFill}
                  >
                    {label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {tooltip && (
        <div
          className="tooltip"
          role="status"
          aria-live="polite"
          style={{
            left: Math.min(tooltip.x + 14, Math.max(8, window.innerWidth - 476)),
            top: Math.min(tooltip.y + 16, Math.max(8, window.innerHeight - 130)),
          }}
        >
          <div className="tooltip-header">
            <span className="tooltip-name">{tooltip.node.name}</span>
            <span className="tooltip-kind">{tooltip.node.kind}</span>
          </div>
          {tooltip.node.file && (
            <div className="tooltip-loc">
              {tooltip.node.file}
              {tooltip.node.line !== null ? `:${tooltip.node.line}` : ""}
            </div>
          )}
          <div className="tooltip-stats">
            {tooltip.node.value.toLocaleString()} samples (
            {((tooltip.node.value / totalSamples) * 100).toFixed(2)}% total
            {isZoomed
              ? `, ${((tooltip.node.value / activeSamples) * 100).toFixed(2)}% view`
              : ""}
            ) · self: {tooltip.node.self.toLocaleString()}
          </div>
        </div>
      )}
    </div>
  );
}
