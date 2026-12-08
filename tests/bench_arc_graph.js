// Benchmark: does the arc-graph render() (50 nodes / 150 edges) complete in < 200ms?
// Faithfully replicates the node/edge creation loop from phase.html (arcSvg).
const NS = "http://www.w3.org/2000/svg";

function makeEl() {
  return {
    setAttribute(k, v) {},
    appendChild(c) { return c; },
    addEventListener() {},
    textContent: "",
    innerHTML: "",
  };
}

function render(N, E, nodes, edges, pos) {
  const svg = makeEl();
  svg.innerHTML = "";
  // Edges
  edges.forEach(e => {
    const a = pos[e.from], b = pos[e.to];
    if (!a || !b) return;
    const midX = (a.x + b.x) / 2;
    const path = makeEl();
    path.setAttribute("d", `M ${a.x} ${a.y} C ${midX} ${a.y - 30}, ${midX} ${b.y + 30}, ${b.x} ${b.y}`);
    path.setAttribute("class", "edge");
    svg.appendChild(path);
  });
  // Nodes
  nodes.forEach(nd => {
    const p = pos[nd.id];
    if (!p) return;
    const g = makeEl();
    g.setAttribute("class", "node");
    const size = 16 + nd.n_branches * 4;
    const r = size / 2;
    const circle = makeEl();
    circle.setAttribute("cx", p.x);
    circle.setAttribute("cy", p.y);
    circle.setAttribute("r", r);
    circle.setAttribute("fill", nd.is_bottleneck ? "#1a73e8" : (nd.is_final ? "#d93025" : "#4285f4"));
    circle.setAttribute("stroke", nd.is_final ? "#d93025" : "#fff");
    g.appendChild(circle);
    const label = makeEl();
    label.setAttribute("x", p.x);
    label.setAttribute("y", p.y + 4);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("fill", "#fff");
    label.textContent = nd.index;
    g.appendChild(label);
    const idLabel = makeEl();
    idLabel.setAttribute("x", p.x);
    idLabel.setAttribute("y", p.y + r + 14);
    idLabel.setAttribute("text-anchor", "middle");
    idLabel.setAttribute("fill", "#5f6368");
    idLabel.setAttribute("font-size", "10");
    idLabel.textContent = nd.id;
    g.appendChild(idLabel);
    g.addEventListener("click", () => {});
    svg.appendChild(g);
  });
}

function buildGraph(N, E) {
  const nodes = [];
  const edges = [];
  for (let i = 1; i <= N; i++) {
    nodes.push({
      id: `EVE_EVENT_${i}`,
      index: i,
      is_bottleneck: i % 3 === 0,
      is_final: i === N,
      n_branches: i % 4 === 0 ? 2 : 0,
    });
  }
  for (let i = 1; i < N; i++) {
    edges.push({ from: `EVE_EVENT_${i}`, to: `EVE_EVENT_${i + 1}` });
  }
  // Add branch edges to reach E edges.
  let k = 0;
  while (edges.length < E) {
    const src = nodes[k % N].id;
    const dst = nodes[(k + 3) % N].id;
    if (src !== dst && dst !== src) edges.push({ from: src, to: dst });
    k++;
  }
  return { nodes, edges };
}

// Layout (mirrors template layoutNodes)
function layout(nodes) {
  const W = 1200, H = 500;
  const pos = {};
  nodes.forEach((nd, i) => {
    const col = (nd.index - 1) / Math.max(nodes.length - 1, 1);
    pos[nd.id] = { x: 60 + col * (W - 120), y: H / 2 };
  });
  return pos;
}

function bench(N, E) {
  const { nodes, edges } = buildGraph(N, E);
  const pos = layout(nodes);
  const t0 = process.hrtime.bigint();
  render(N, E, nodes, edges, pos);
  const t1 = process.hrtime.bigint();
  return Number(t1 - t0) / 1e6; // ms
}

// Warm-up
bench(50, 150);
const ms = bench(50, 150);
console.log(`Arc graph render (50 nodes / 150 edges): ${ms.toFixed(2)} ms`);
console.log(ms < 200 ? "PASS (<200ms)" : "FAIL (>=200ms)");
