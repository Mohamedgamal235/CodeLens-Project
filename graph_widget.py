"""
Interactive, click-to-expand project graph.

Replaces the old static Plotly "hairball" diagram with a proper explorable
diagram, built on vis-network (loaded from a CDN):

  1. Collapsed view: a Project box connected to one box per File. Thin
     labeled lines already show which files relate to which (imports /
     calls / extends) so the big picture is visible before clicking anything.
  2. Click a file box: it expands in place to reveal that file's classes,
     functions, and methods as smaller nodes underneath it.
  3. Click a file box again: it collapses back down.
  4. Relations between individual functions/classes (calls, extends/
     inheritance) are drawn as soon as both endpoints are visible — expand
     both files involved and the connecting lines appear automatically.

Everything after the initial data payload runs entirely in the browser, so
expand/collapse is instant and needs no server round-trip.
"""

import json
from typing import Any, Dict


_TEMPLATE = r"""
<div id="codelens-graph-root" style="width:100%;">
  <div id="codelens-graph-toolbar" style="display:flex;gap:10px;align-items:center;margin-bottom:8px;font-family:-apple-system,Segoe UI,Roboto,sans-serif;">
    <span style="color:#94A3B8;font-size:12px;">Click a file box to expand its classes/functions. Click again to collapse.</span>
    <button id="codelens-expand-all" style="margin-left:auto;background:#1E293B;color:#E2E8F0;border:1px solid #334155;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;">Expand all</button>
    <button id="codelens-collapse-all" style="background:#1E293B;color:#E2E8F0;border:1px solid #334155;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;">Collapse all</button>
  </div>
  <div id="codelens-graph-canvas" style="width:100%;height:__HEIGHT__px;background:#0B1120;border:1px solid #1E293B;border-radius:10px;"></div>
  <div id="codelens-graph-legend" style="display:flex;flex-wrap:wrap;gap:14px;margin-top:8px;font-family:-apple-system,Segoe UI,Roboto,sans-serif;font-size:12px;color:#CBD5E1;">
    <span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:#A78BFA;margin-right:5px;"></span>Project</span>
    <span><span style="display:inline-block;width:10px;height:10px;background:#34D399;margin-right:5px;"></span>File</span>
    <span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:#FBBF24;margin-right:5px;"></span>Class</span>
    <span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:#FB7185;margin-right:5px;"></span>Function / Method</span>
    <span><span style="display:inline-block;width:16px;height:2px;background:#F59E0B;margin-right:5px;vertical-align:middle;"></span>imports</span>
    <span><span style="display:inline-block;width:16px;height:2px;background:#60A5FA;margin-right:5px;vertical-align:middle;"></span>extends</span>
    <span><span style="display:inline-block;width:16px;height:2px;background:#FB7185;margin-right:5px;vertical-align:middle;"></span>calls</span>
  </div>
  <div id="codelens-graph-tooltip" style="display:none;position:fixed;z-index:9999;background:#0F172A;border:1px solid #334155;border-radius:8px;padding:8px 10px;font-family:-apple-system,Segoe UI,Roboto,sans-serif;font-size:12px;color:#E2E8F0;max-width:320px;pointer-events:none;"></div>
</div>

<script src="https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js"></script>
<script>
(function () {
  const DATA = __DATA_JSON__;

  const KIND_COLOR = { class: "#FBBF24", interface: "#FBBF24", record: "#FBBF24", enum: "#FBBF24",
                        function: "#FB7185", method: "#FB7185" };
  const REL_COLOR = { imports: "#F59E0B", extends: "#60A5FA", calls: "#FB7185" };

  const nodes = new vis.DataSet();
  const edges = new vis.DataSet();

  const expanded = new Set();

  // --- Project + File boxes (always visible) ------------------------------
  nodes.add({
    id: DATA.project.id,
    label: DATA.project.label,
    shape: "star",
    color: { background: "#A78BFA", border: "#7C3AED" },
    font: { color: "#0B1120", size: 16, bold: true },
    size: 26,
    level: 0,
  });

  const fileById = {};
  DATA.files.forEach(f => {
    fileById[f.id] = f;
    nodes.add({
      id: f.id,
      label: f.label,
      shape: "box",
      color: { background: "#34D399", border: "#059669", highlight: { background: "#6EE7B7", border: "#059669" } },
      font: { color: "#0B1120", size: 13 },
      margin: 8,
      level: 1,
      title: null,
      _tooltip: `<b>${f.path}</b><br>Language: ${f.language}<br>Lines: ${f.lines}<br><i>Click to expand</i>`,
    });
    edges.add({ id: "contains::" + f.id, from: DATA.project.id, to: f.id, color: { color: "#475569" }, width: 1, dashes: false, smooth: { type: "cubicBezier", roundness: 0.5 } });
  });

  // File-to-file relation edges (aggregated), visible immediately.
  DATA.fileRelations.forEach((rel, i) => {
    const kinds = Object.keys(rel.kinds);
    const primary = kinds.includes("calls") ? "calls" : (kinds.includes("extends") ? "extends" : "imports");
    const label = kinds.map(k => `${k} (${rel.kinds[k]})`).join(", ");
    edges.add({
      id: "filerel::" + i,
      from: rel.source,
      to: rel.target,
      color: { color: REL_COLOR[primary] || "#64748B", opacity: 0.55 },
      dashes: primary !== "imports",
      width: 1.5,
      smooth: { type: "curvedCW", roundness: 0.2 },
      title: label,
    });
  });

  function symbolNodeId(id) { return id; }

  function expandFile(fileNode) {
    const path = fileNode.path;
    const syms = DATA.symbols[path] || [];
    if (syms.length === 0) return;

    const angleStep = (2 * Math.PI) / Math.max(syms.length, 1);
    syms.forEach((s, idx) => {
      nodes.add({
        id: symbolNodeId(s.id),
        label: s.label,
        shape: (s.kind === "class" || s.kind === "interface" || s.kind === "enum" || s.kind === "record") ? "dot" : "dot",
        color: { background: KIND_COLOR[s.kind] || "#94A3B8", border: "#0B1120" },
        font: { color: "#E2E8F0", size: 11 },
        size: (s.kind === "class") ? 12 : 9,
        level: 2,
        _parent: fileNode.id,
        title: null,
        _tooltip: `<b>${s.kind}: ${s.label}</b><br>File: ${path}<br>Line: ${s.line}`,
      });
      edges.add({
        id: "owns::" + s.id,
        from: fileNode.id,
        to: s.id,
        color: { color: "#334155" },
        width: 1,
        length: 90,
      });
    });

    // Symbol-level relations where BOTH endpoints are now visible.
    DATA.symbolRelations.forEach((rel, i) => {
      if (nodes.get(rel.source) && nodes.get(rel.target)) {
        const edgeId = "symrel::" + rel.source + "::" + rel.target + "::" + rel.type;
        if (!edges.get(edgeId)) {
          edges.add({
            id: edgeId,
            from: rel.source,
            to: rel.target,
            arrows: rel.type === "extends" ? "to" : "to;from".split(";")[0],
            color: { color: REL_COLOR[rel.type] || "#94A3B8", opacity: 0.8 },
            dashes: rel.type === "calls",
            width: rel.type === "extends" ? 2 : 1,
            smooth: { type: "curvedCW", roundness: 0.15 },
            title: rel.type,
          });
        }
      }
    });

    expanded.add(fileNode.id);
    nodes.update({ id: fileNode.id, color: { background: "#6EE7B7", border: "#059669" } });
  }

  function collapseFile(fileNode) {
    const path = fileNode.path;
    const syms = DATA.symbols[path] || [];
    syms.forEach(s => {
      edges.forEach(e => {
        if (e.from === s.id || e.to === s.id) edges.remove(e.id);
      });
      if (nodes.get(s.id)) nodes.remove(s.id);
    });
    expanded.delete(fileNode.id);
    nodes.update({ id: fileNode.id, color: { background: "#34D399", border: "#059669" } });
  }

  function toggleFile(fileId) {
    const fileNode = fileById[fileId];
    if (!fileNode) return;
    if (expanded.has(fileId)) collapseFile(fileNode); else expandFile(fileNode);
  }

  const container = document.getElementById("codelens-graph-canvas");
  const options = {
    layout: { improvedLayout: true },
    physics: {
      enabled: true,
      solver: "forceAtlas2Based",
      forceAtlas2Based: { gravitationalConstant: -60, springLength: 110, springConstant: 0.06, avoidOverlap: 0.6 },
      stabilization: { iterations: 150 },
    },
    interaction: { hover: true, tooltipDelay: 100, dragNodes: true, zoomView: true },
    nodes: { borderWidth: 1.5 },
    edges: { arrows: { to: { enabled: false } }, smooth: true },
  };

  const network = new vis.Network(container, { nodes, edges }, options);

  network.on("click", function (params) {
    if (params.nodes.length > 0) {
      const id = params.nodes[0];
      if (fileById[id]) toggleFile(id);
    }
  });

  // Custom tooltip (vis-network's built-in title only supports plain text
  // reliably; we want small HTML tooltips).
  const tooltip = document.getElementById("codelens-graph-tooltip");
  network.on("hoverNode", function (params) {
    const n = nodes.get(params.node);
    if (n && n._tooltip) {
      tooltip.innerHTML = n._tooltip;
      tooltip.style.display = "block";
    }
  });
  network.on("blurNode", function () { tooltip.style.display = "none"; });
  container.addEventListener("mousemove", function (e) {
    tooltip.style.left = (e.clientX + 16) + "px";
    tooltip.style.top = (e.clientY + 16) + "px";
  });

  document.getElementById("codelens-expand-all").addEventListener("click", function () {
    DATA.files.forEach(f => { if (!expanded.has(f.id)) expandFile(f); });
  });
  document.getElementById("codelens-collapse-all").addEventListener("click", function () {
    DATA.files.slice().forEach(f => { if (expanded.has(f.id)) collapseFile(f); });
  });
})();
</script>
"""


def render_interactive_graph(graph_data: Dict[str, Any], height: int = 720) -> str:
    """Return a full HTML/JS snippet for st.components.v1.html(...)."""
    payload = json.dumps(graph_data)
    html = _TEMPLATE.replace("__DATA_JSON__", payload).replace("__HEIGHT__", str(height))
    return html
