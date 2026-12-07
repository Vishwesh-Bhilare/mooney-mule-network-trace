"use client";
import { useEffect, useRef } from "react";
import type { Core } from "cytoscape";
import { commColor } from "@/lib/risk";

export type GNode = { id: string; label: string; risk: number; rcolor: string; comm: number | null; size: number; ext: boolean };
export type GEdge = { id: string; source: string; target: string; count: number; amount: number; w: number; flow?: boolean };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const STYLE: any[] = [
  { selector: "node", style: { shape: "hexagon", "background-color": "data(color)", label: "data(label)", color: "#ffffff", "font-size": 9, "font-weight": "bold", width: "data(size)", height: "data(size)", "border-width": 2, "border-color": "#ffffff" } },
  { selector: "node.ext", style: { "border-style": "dashed", "border-width": 2, "border-color": "#94a3b8", opacity: 0.9 } },
  { selector: "node.sel", style: { "border-style": "solid", "border-width": 3.5, "border-color": "#2563eb" } },
  { selector: "node.route", style: { "border-style": "solid", "border-width": 5, "border-color": "#14565e" } },
  { selector: "edge", style: { "curve-style": "bezier", "target-arrow-shape": "triangle", "line-color": "#b6c0d1", "target-arrow-color": "#b6c0d1", width: "data(w)", opacity: 0.9 } },
  { selector: "edge.flow", style: { "line-color": "#d92d20", "target-arrow-color": "#d92d20", opacity: 0.95 } },
  { selector: "edge.hl", style: { "line-color": "#b91c1c", "target-arrow-color": "#b91c1c", width: 5, opacity: 1 } },
  { selector: "edge.route", style: { "line-color": "#b02a2e", "target-arrow-color": "#b02a2e", width: 5, opacity: 1 } },
];

type Props = {
  nodes: GNode[]; edges: GEdge[]; resetKey: string; selected: string | null; onSelect: (id: string | null) => void;
  mode: "risk" | "community"; highlight: string[];
  route?: string[]; /* accounts in selected-route order: teal ring + "n·label" */
};

export default function GraphView({ nodes, edges, resetKey, selected, onSelect, mode, highlight, route }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const lastKey = useRef<string>("");
  const onSelectRef = useRef(onSelect);
  const modeRef = useRef(mode);
  const hlRef = useRef(highlight);
  const routeRef = useRef(route);
  useEffect(() => {
    onSelectRef.current = onSelect;
    modeRef.current = mode;
    hlRef.current = highlight;
    routeRef.current = route;
  });

  const paint = (cy: Core) => {
    cy.nodes().forEach((n) => {
      n.data("color", modeRef.current === "community" ? commColor(n.data("comm")) : n.data("rcolor"));
      if (n.data("origLabel")) n.data("label", n.data("origLabel"));
    });
    cy.edges().removeClass("hl");
    hlRef.current.forEach((id) => cy.getElementById(id).addClass("hl"));
    cy.nodes().removeClass("route");
    cy.edges().removeClass("route");
    (routeRef.current ?? []).forEach((id, i) => {
      const n = cy.getElementById(id);
      if (n.nonempty()) { n.addClass("route"); n.data("label", `${i + 1}·${n.data("label")}`); }
    });
    (routeRef.current ?? []).slice(1).forEach((id, i) => {
      const e = cy.edges().filter((x) => x.source().id() === (routeRef.current ?? [])[i] && x.target().id() === id);
      e.addClass("route");
    });
  };

  useEffect(() => {
    let alive = true;
    (async () => {
      const cytoscape = (await import("cytoscape")).default;
      if (!alive || !box.current) return;
      if (!cyRef.current) {
        const cy = cytoscape({ container: box.current, elements: [], style: STYLE, wheelSensitivity: 0.3 });
        cy.on("tap", "node", (e) => onSelectRef.current(e.target.id()));
        cy.on("tap", (e) => {
          if (e.target === cy) onSelectRef.current(null);
        });
        cyRef.current = cy;
      }
      const cy = cyRef.current;
      if (lastKey.current !== resetKey) {
        cy.elements().remove();
        lastKey.current = resetKey;
      }
      let added = 0;
      for (const n of nodes) {
        if (cy.getElementById(n.id).empty()) {
          cy.add({ group: "nodes", data: { ...n, color: n.rcolor, origLabel: n.label }, classes: n.ext ? "ext" : "" });
          added++;
        }
      }
      for (const e of edges) {
        if (cy.getElementById(e.id).empty()) {
          cy.add({ group: "edges", data: { ...e }, classes: e.flow ? "flow" : "" });
          added++;
        }
      }
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      if (added) cy.layout({ name: "cose", animate: false, nodeRepulsion: 9000 } as any).run();
      paint(cy);
    })();
    return () => {
      alive = false;
    };
  }, [nodes, edges, resetKey]);

  useEffect(() => {
    if (cyRef.current) paint(cyRef.current);
  }, [mode, highlight, route]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("sel");
    if (selected) cy.getElementById(selected).addClass("sel");
  }, [selected, nodes]);

  useEffect(
    () => () => {
      cyRef.current?.destroy();
      cyRef.current = null;
    },
    [],
  );

  return <div ref={box} className="cy" />;
}
