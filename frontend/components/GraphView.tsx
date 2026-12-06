"use client";
import { useEffect, useRef } from "react";
import type { Core } from "cytoscape";
import { commColor } from "@/lib/risk";

export type GNode = { id: string; label: string; risk: number; rcolor: string; comm: number | null; size: number; ext: boolean };
export type GEdge = { id: string; source: string; target: string; count: number; amount: number; w: number };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const STYLE: any[] = [
  { selector: "node", style: { "background-color": "data(color)", label: "data(label)", color: "#d7e0f0", "font-size": 9, width: "data(size)", height: "data(size)" } },
  { selector: "node.ext", style: { "border-style": "dashed", "border-width": 2, "border-color": "#7d8ca8", opacity: 0.85 } },
  { selector: "node.sel", style: { "border-style": "solid", "border-width": 3, "border-color": "#ffffff" } },
  { selector: "edge", style: { "curve-style": "bezier", "target-arrow-shape": "triangle", "line-color": "#22d3ee66", "target-arrow-color": "#22d3ee", width: "data(w)", opacity: 0.8 } },
  { selector: "edge.hl", style: { "line-color": "#ef4444", "target-arrow-color": "#ef4444", width: 4, opacity: 1 } },
];

type Props = {
  nodes: GNode[]; edges: GEdge[]; resetKey: string; selected: string | null; onSelect: (id: string | null) => void;
  mode: "risk" | "community"; highlight: string[];
};

export default function GraphView({ nodes, edges, resetKey, selected, onSelect, mode, highlight }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const lastKey = useRef<string>("");
  const onSelectRef = useRef(onSelect);
  const modeRef = useRef(mode);
  const hlRef = useRef(highlight);
  useEffect(() => {
    onSelectRef.current = onSelect;
    modeRef.current = mode;
    hlRef.current = highlight;
  });

  const paint = (cy: Core) => {
    cy.nodes().forEach((n) => n.data("color", modeRef.current === "community" ? commColor(n.data("comm")) : n.data("rcolor")));
    cy.edges().removeClass("hl");
    hlRef.current.forEach((id) => cy.getElementById(id).addClass("hl"));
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
          cy.add({ group: "nodes", data: { ...n, color: n.rcolor }, classes: n.ext ? "ext" : "" });
          added++;
        }
      }
      for (const e of edges) {
        if (cy.getElementById(e.id).empty()) {
          cy.add({ group: "edges", data: { ...e } });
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
  }, [mode, highlight]);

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
