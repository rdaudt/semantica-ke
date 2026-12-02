const $ = (id) => document.getElementById(id);
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
let graph;
let cy;
let result;

function element(tag, text, parent) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

function sourceLink(parent, title, url) {
  const link = element("a", title, parent);
  if (/^https?:\/\//i.test(url || "")) {
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
}

async function request(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Check the question and retrieval settings.");
  }
  return data;
}

function fit(elements, animate = false) {
  if (!cy || !elements?.length) return;
  cy.stop();
  if (animate && !reducedMotion.matches) {
    cy.animate({ fit: { eles: elements, padding: 72 } }, { duration: 440 });
  } else {
    cy.fit(elements, 72);
  }
}

function inspect(item) {
  const panel = $("inspector");
  panel.replaceChildren();
  element("h3", item.label, panel);
  const data = item.record;
  const provenance = { ...data.properties, ...data.metadata };
  const list = element("dl", "", panel);
  for (const [key, value] of Object.entries(provenance)) {
    if (value == null || value === "") continue;
    element("dt", key.replaceAll("_", " "), list);
    const field = element("dd", "", list);
    if (key === "url") sourceLink(field, "Open source", value);
    else field.textContent = Array.isArray(value) ? value.join(", ") : String(value);
  }
}

function spotlight(items = []) {
  if (!cy) return;
  cy.elements().removeClass("dim lit");
  if (result && result.snapshot_id !== graph.snapshot_id) {
    $("graph-status").textContent = "Snapshot mismatch. Restart both services against the same published snapshot.";
    fit(cy.elements());
    return;
  }
  const ids = new Set(items.flatMap((item) => item.edge_ids));
  const edges = cy.edges().filter((edge) => ids.has(edge.data("record").id));
  const visible = edges.union(edges.connectedNodes());
  if (visible.length) {
    cy.elements().difference(visible).addClass("dim");
    visible.addClass("lit");
    fit(visible, true);
  } else {
    fit(cy.elements());
  }
  $("graph-status").textContent = visible.length
    ? "Evidence paths · " + edges.length + " highlighted relationships"
    : items.some((item) => item.graph_path.length)
      ? "See the returned steps in the evidence cards."
      : graph.nodes.length + " nodes · " + graph.edges.length + " relationships";
}

async function loadGraph() {
  try {
    graph = await request("/demo/graph");
    const labels = new Map(graph.nodes.map((node) => [node.id, node.content]));
    const elements = [
      ...graph.nodes.map((node) => ({ data: {
        id: "node-" + node.id, type: node.type, record: node,
        label: node.content || node.type,
      } })),
      ...graph.edges.map((edge) => ({ data: {
        id: "edge-" + edge.id, source: "node-" + edge.source, target: "node-" + edge.target,
        label: labels.get(edge.source) + " → " + edge.type + " → " + labels.get(edge.target),
        predicate: edge.type, record: edge,
      } })),
    ];
    cy = cytoscape({
      container: $("graph"), elements, layout: { name: "cose", animate: false, nodeRepulsion: 10000 },
      style: [
        { selector: "node", style: { label: "data(label)", color: "#f2f4fb", "font-size": 11,
          "text-wrap": "ellipsis", "text-max-width": 110, "text-margin-y": -7,
          "text-valign": "top", "background-color": "#78ead8", width: 16, height: 16 } },
        { selector: "node[type = 'Statement']", style: { shape: "round-rectangle", "background-color": "#bba7ff" } },
        { selector: "node[type = 'Action']", style: { shape: "diamond", "background-color": "#81baff" } },
        { selector: "edge", style: { "curve-style": "bezier", "line-color": "#697b9c",
          "target-arrow-shape": "triangle", "target-arrow-color": "#697b9c", width: 1.5 } },
        { selector: ".dim", style: { opacity: 0.2 } },
        { selector: "node.lit", style: { "border-width": 2, "border-color": "#ffd58a" } },
        { selector: "edge.lit", style: { label: "data(predicate)", color: "#ffd58a", "font-size": 10,
          "line-color": "#ffd58a", "target-arrow-color": "#ffd58a", width: 3 } },
      ],
    });
    cy.on("tap", "node, edge", (event) => inspect(event.target.data()));
    spotlight(result?.evidence);
  } catch (error) {
    $("graph-status").textContent = error.message;
  }
}

$("search").addEventListener("input", () => {
  const list = $("matches");
  const query = $("search").value.trim().toLowerCase();
  list.replaceChildren();
  list.hidden = !query;
  if (!query || !cy) return;
  const matches = cy.elements().filter((entry) => {
    const { label, record } = entry.data();
    return [label, record.type, record.metadata?.section, record.properties?.section]
      .some((value) => String(value ?? "").toLowerCase().includes(query));
  });
  for (const match of matches) {
    const button = element("button", match.data("label"), element("li", "", list));
    button.onclick = () => {
      inspect(match.data());
      cy.elements().removeClass("dim lit");
      match.addClass("lit");
      fit(match.isEdge() ? match.union(match.connectedNodes()) : match, true);
      if (!result || result.snapshot_id === graph.snapshot_id) {
        $("graph-status").textContent = "Search result · " + match.data("label");
      }
    };
  }
  if (!matches.length) element("li", "No graph matches", list);
});

$("fit").onclick = () => fit(cy?.elements());
$("reset").onclick = () => {
  $("search").value = "";
  $("matches").hidden = true;
  $("inspector").replaceChildren();
  spotlight();
};
$("all-paths").onclick = () => spotlight(result.evidence);

function renderResult(data) {
  $("result").hidden = false;
  $("route").textContent = "Retrieval · " + data.mode_used;
  $("answers").replaceChildren();
  $("evidence").replaceChildren();
  const cards = data.evidence.map((item, index) => {
    const card = element("details", "", $("evidence"));
    element("summary", (index + 1) + ". " + item.title + " · " + (item.section || item.source_type), card);
    element("p", item.excerpt, card);
    sourceLink(card, "Open WorkSafeBC source", item.url);
    if (item.graph_path.length) {
      const path = element("ol", "", card);
      for (const step of item.graph_path) {
        element("li", step.source + " → " + step.target + " (" + step.predicate + ", " + step.direction + ")", path);
      }
      if (item.edge_ids.length) element("button", "Spotlight this path", card).onclick = () => spotlight([item]);
    }
    return card;
  });
  if (!cards.length) element("p", "No evidence returned.", $("evidence"));
  $("all-paths").hidden = !data.evidence.some((item) => item.edge_ids.length);
  const article = element("article", "", $("answers"));
  element("h3", "With retrieved context", article);
  const answer = element("p", "", article);
  for (const part of data.answer.split(/(\[\d+\])/)) {
    const indices = data.citation_evidence[part.slice(1, -1)];
    if (!/^\[\d+\]$/.test(part) || !indices) {
      answer.append(part);
      continue;
    }
    const button = element("button", part, answer);
    button.className = "citation";
    button.onclick = () => {
      const selected = new Set(indices.map((index) => index - 1));
      cards.forEach((card, index) => { card.open = selected.has(index); });
      spotlight(indices.map((index) => data.evidence[index - 1]));
      const summary = cards[indices[0] - 1].querySelector("summary");
      summary.focus();
    };
  }
  if (data.comparison !== null) {
    const comparison = element("article", "", $("answers"));
    element("h3", "Without retrieved context", comparison);
    element("p", data.comparison, comparison);
  }
  spotlight(data.evidence);
}

function download(content, extension) {
  const blob = new Blob([content], { type: "text/" + (extension === "txt" ? "plain" : "html") + ";charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "worksafebc-answer." + extension;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$("ask").onsubmit = async (event) => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  const button = event.submitter;
  button.disabled = true;
  $("ask-status").textContent = "Retrieving evidence and preparing the answer…";
  $("result").hidden = true;
  result = null;
  spotlight();
  try {
    result = await request("/demo/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: fields.get("prompt"), mode: fields.get("mode"), top_k: Number(fields.get("top_k")),
        model: fields.get("model"), compare: fields.has("compare"),
      }),
    });
    renderResult(result);
    $("ask-status").textContent = "";
    $("html-download").onclick = () => download(result.html, "html");
    $("text-download").onclick = () => download([
      fields.get("prompt"), result.answer, "Retrieval: " + result.mode_used,
      ...result.sources.map((source) => "[" + source.citation + "] " + source.title
        + (source.section ? " §" + source.section : "") + " — " + source.url),
      ...(result.comparison === null ? [] : ["Without retrieved context", result.comparison]),
    ].join("\n\n"), "txt");
  } catch (error) {
    $("ask-status").textContent = error.message;
  } finally {
    button.disabled = false;
  }
};

loadGraph();
