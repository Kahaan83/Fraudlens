import cytoscape from "cytoscape";
import { useEffect, useRef } from "react";

import type { CaseDetail } from "../lib/report";

type Graph = NonNullable<CaseDetail["graph"]>;

/**
 * The agent writes the network itself, and it sometimes shortens an id (`H44P` for node `ACC-H44P`)
 * or repeats an edge. Cytoscape throws on either and the whole case page goes blank, so each end is
 * matched to the one node that ends in it, and edges that still point nowhere or repeat are dropped.
 */
export function tidyGraph(graph: Graph): Graph {
  const ids = graph.nodes.map((n) => n.id);
  const known = new Set(ids);
  const resolve = (end: string) => {
    if (known.has(end)) return end;
    const matches = ids.filter((id) => id.endsWith(`-${end}`));
    return matches.length === 1 ? matches[0] : null;
  };
  const seen = new Set<string>();
  const edges: Graph["edges"] = [];
  for (const e of graph.edges) {
    const source = resolve(e.source);
    const target = resolve(e.target);
    if (!source || !target || seen.has(`${source}->${target}`)) continue;
    seen.add(`${source}->${target}`);
    edges.push({ ...e, source, target });
  }
  const nodes = graph.nodes.filter((n, i) => ids.indexOf(n.id) === i);
  return { ...graph, nodes, edges };
}

/** Edges that lie on a cycle: both ends in the same strongly connected component (Tarjan). */
export function cycleEdges(graph: Graph): Set<string> {
  const next = new Map<string, string[]>();
  for (const e of graph.edges) next.set(e.source, [...(next.get(e.source) ?? []), e.target]);
  const index = new Map<string, number>();
  const low = new Map<string, number>();
  const comp = new Map<string, number>();
  const stack: string[] = [];
  let counter = 0;
  let comps = 0;
  function visit(v: string) {
    index.set(v, counter); low.set(v, counter); counter += 1; stack.push(v);
    for (const w of next.get(v) ?? []) {
      if (!index.has(w)) { visit(w); low.set(v, Math.min(low.get(v)!, low.get(w)!)); }
      else if (!comp.has(w)) low.set(v, Math.min(low.get(v)!, index.get(w)!));
    }
    if (low.get(v) === index.get(v)) {
      let w: string;
      do { w = stack.pop()!; comp.set(w, comps); } while (w !== v);
      comps += 1;
    }
  }
  for (const n of graph.nodes) if (!index.has(n.id)) visit(n.id);
  return new Set(graph.edges
    .filter((e) => e.source === e.target || (comp.has(e.source) && comp.get(e.source) === comp.get(e.target)))
    .map((e) => `${e.source}->${e.target}`));
}

/** Undirected hop count from the subject to every account (unreachable accounts are left out). */
export function hopsFromSubject(graph: { nodes: { id: string; subject?: boolean }[]; edges: { source: string; target: string }[] }) {
  const hops = new Map<string, number>();
  const start = graph.nodes.filter((n) => n.subject).map((n) => n.id);
  start.forEach((id) => hops.set(id, 0));
  for (let frontier = start; frontier.length > 0;) {
    const next: string[] = [];
    for (const id of frontier) {
      for (const e of graph.edges) {
        const other = e.source === id ? e.target : e.target === id ? e.source : null;
        if (other !== null && !hops.has(other)) { hops.set(other, hops.get(id)! + 1); next.push(other); }
      }
    }
    frontier = next;
  }
  return hops;
}

function token(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** The report's network: the subject filled teal, counterparties outlined, cycle edges amber. */
export default function NetworkGraph({ graph: raw }: { graph: Graph }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!box.current) return;
    const graph = tidyGraph(raw);
    const onCycle = cycleEdges(graph);
    const hops = hopsFromSubject(graph);
    const cy = cytoscape({
      container: box.current,
      elements: [
        ...graph.nodes.map((n) => ({ data: { id: n.id, label: n.id }, classes: n.subject ? "subject" : "" })),
        ...graph.edges.map((e) => ({
          data: { id: `${e.source}->${e.target}`, source: e.source, target: e.target },
          classes: onCycle.has(`${e.source}->${e.target}`) ? "cycle" : "",
        })),
      ],
      style: [
        { selector: "node", style: {
          label: "data(label)", "font-family": "IBM Plex Mono, monospace", "font-size": 11, color: token("--ink"),
          "text-valign": "bottom", "text-margin-y": 6, width: 18, height: 18,
          "text-background-color": token("--paper"), "text-background-opacity": 0.85, "text-background-padding": "2px",
          "background-color": token("--paper"), "border-width": 2, "border-color": token("--mute"),
        } },
        { selector: "node.subject", style: { "background-color": token("--teal-mark"), "border-color": token("--teal-mark") } },
        { selector: "edge", style: {
          width: 1.5, "line-color": token("--mute"), "target-arrow-color": token("--mute"),
          "target-arrow-shape": "triangle", "curve-style": "bezier",
        } },
        { selector: "edge.cycle", style: { width: 2.5, "line-color": token("--amber"), "target-arrow-color": token("--amber") } },
      ],
      // Rings by hop distance from the subject: a force layout piled a real 13-account star into a knot of labels.
      layout: {
        name: "concentric", animate: false, padding: 24, minNodeSpacing: 56, levelWidth: () => 1,
        concentric: (node: cytoscape.NodeSingular) => -(hops.get(node.id()) ?? 99),
      },
      userZoomingEnabled: false,
      maxZoom: 1.2, // a small network would otherwise zoom its labels to headline size
    });
    return () => cy.destroy();
  }, [raw]);

  return <div ref={box} className="graph" role="img" aria-label={`Network of ${raw.nodes.length} accounts`} />;
}
