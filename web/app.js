const recipeInput = document.querySelector("#recipe-file");
const dropZone = document.querySelector("#drop-zone");
const fileName = document.querySelector("#file-name");
const analyzeButton = document.querySelector("#analyze-button");
const includeAi = document.querySelector("#include-ai");
const statusMessage = document.querySelector("#status-message");
const errorMessage = document.querySelector("#error-message");
const results = document.querySelector("#results");
const downloadMarkdownButton = document.querySelector("#download-markdown");
const downloadJsonButton = document.querySelector("#download-json");
const themeToggle = document.querySelector("#theme-toggle");
const themeColorMeta = document.querySelector('meta[name="theme-color"]');

let selectedFile = null;
let latestResult = null;
const flowDiagramRenderIds = new Map();
const flowDiagramSources = new Map();
let mermaidTheme = null;

function getSavedTheme() {
  try {
    return window.localStorage.getItem("integration-copilot-theme");
  } catch {
    return null;
  }
}

function applyTheme(theme, {persist = false} = {}) {
  const isDark = theme === "dark";
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
  document.documentElement.style.colorScheme = isDark ? "dark" : "light";
  themeToggle.setAttribute("aria-pressed", String(isDark));
  themeToggle.setAttribute(
    "aria-label",
    `Switch to ${isDark ? "light" : "dark"} theme`,
  );
  themeToggle.querySelector(".theme-toggle-label").textContent =
    isDark ? "Light theme" : "Dark theme";
  themeColorMeta.setAttribute("content", isDark ? "#101827" : "#f5f7fb");
  if (persist) {
    try {
      window.localStorage.setItem("integration-copilot-theme", theme);
    } catch {
      // Theme remains active when browser storage is unavailable.
    }
  }
}

const savedTheme = getSavedTheme();
const systemPrefersDark = window.matchMedia?.(
  "(prefers-color-scheme: dark)",
).matches;
applyTheme(
  savedTheme === "dark" || savedTheme === "light"
    ? savedTheme
    : systemPrefersDark
      ? "dark"
      : "light",
);

themeToggle.addEventListener("click", () => {
  applyTheme(
    document.documentElement.dataset.theme === "dark" ? "light" : "dark",
    {persist: true},
  );
  for (const [containerId, source] of flowDiagramSources) {
    void renderFlowDiagram(source, containerId);
  }
});

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function addDetail(parent, label, value, className = "") {
  const line = makeElement(
    "p",
    ["detail-line", className].filter(Boolean).join(" "),
  );
  const strong = makeElement("strong", "", `${label}: `);
  line.append(strong, document.createTextNode(value || "Not specified"));
  parent.append(line);
}

function displayError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = false;
  statusMessage.textContent = "";
}

function downloadResult(format) {
  if (!latestResult) {
    return;
  }

  const integrationName = latestResult.documentation.title
    || latestResult.contract.integration.name
    || "integration";
  const filename = integrationName
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "") || "integration";
  const isMarkdown = format === "markdown";
  const content = isMarkdown
    ? latestResult.markdown
    : `${JSON.stringify(latestResult, null, 2)}\n`;
  const mimeType = isMarkdown
    ? "text/markdown;charset=utf-8"
    : "application/json;charset=utf-8";
  const extension = isMarkdown ? "md" : "json";
  const url = URL.createObjectURL(new Blob([content], {type: mimeType}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${filename}.${extension}`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function selectFile(file) {
  if (!file) {
    return;
  }
  if (!file.name.toLowerCase().endsWith(".json")) {
    selectedFile = null;
    fileName.textContent = "Choose a .json file";
    analyzeButton.disabled = true;
    displayError("Please select a Workato recipe export with a .json extension.");
    return;
  }
  selectedFile = file;
  fileName.textContent = file.name;
  analyzeButton.disabled = false;
  errorMessage.hidden = true;
  statusMessage.textContent = "";
}

function displayList(
  container,
  items,
  renderItem,
  emptyMessage = "Not specified in source contract.",
) {
  container.replaceChildren();
  if (!items || items.length === 0) {
    const tag = container.tagName === "UL" ? "li" : "p";
    container.append(makeElement(tag, "empty-state", emptyMessage));
    return;
  }
  for (const [index, item] of items.entries()) {
    container.append(renderItem(item, index));
  }
}

function renderFlowStep(step, providerNames) {
  const item = makeElement("li");
  const line = makeElement("div");
  const typeLabel = step.type === "unsupported"
    ? (step.condition ? "Condition" : "Step")
    : (step.type || "step").replaceAll("_", " ");
  line.append(makeElement("span", "flow-type", typeLabel));

  const parts = [];
  if (step.provider) {
    parts.push(providerNames.get(step.provider) || step.provider);
  }
  parts.push(
    normalizeWorkatoText(step.name || step.operation || step.type || "Step"),
  );
  line.append(
    document.createTextNode(" "),
    makeElement("span", "flow-title", parts.join(" - ")),
  );

  if (step.condition && step.name !== step.condition) {
    line.append(
      makeElement(
        "p",
        "detail-line condition-detail",
        `Condition: ${formatCondition(step.condition)}`,
      ),
    );
  }
  item.append(line);

  if (step.children && step.children.length > 0) {
    const children = makeElement("ol", "flow-list");
    for (const child of step.children) {
      children.append(renderFlowStep(child, providerNames));
    }
    item.append(children);
  }
  return item;
}

async function renderFlowDiagram(source, containerId = "flow-diagram") {
  const container = document.getElementById(containerId);
  flowDiagramSources.set(containerId, source);
  const renderId = (flowDiagramRenderIds.get(containerId) || 0) + 1;
  flowDiagramRenderIds.set(containerId, renderId);
  container.replaceChildren();

  if (!source) {
    container.append(
      makeElement("p", "empty-state", "No flow diagram specified."),
    );
    return;
  }

  const mermaidRenderer = globalThis.mermaid;
  if (!mermaidRenderer) {
    container.append(
      makeElement(
        "p",
        "flow-diagram-error",
        "Mermaid is unavailable. The diagram source is shown below.",
      ),
      makeElement("pre", "flow-diagram-source", source),
    );
    return;
  }

  try {
    const activeTheme = document.documentElement.dataset.theme === "dark"
      ? "dark"
      : "default";
    if (mermaidTheme !== activeTheme) {
      mermaidRenderer.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        theme: activeTheme,
        flowchart: {htmlLabels: false},
      });
      mermaidTheme = activeTheme;
    }

    const {svg} = await mermaidRenderer.render(
      `integration-${containerId}-${renderId}`,
      source,
    );
    if (renderId !== flowDiagramRenderIds.get(containerId)) {
      return;
    }

    const renderedDiagram = makeElement("div", "flow-diagram-rendered");
    renderedDiagram.innerHTML = svg;
    container.replaceChildren(renderedDiagram);
  } catch (error) {
    if (renderId !== flowDiagramRenderIds.get(containerId)) {
      return;
    }
    console.error("Could not render the generated Mermaid flow diagram.", error);
    container.replaceChildren(
      makeElement(
        "p",
        "flow-diagram-error",
        "The diagram could not be rendered. Its Mermaid source is shown below.",
      ),
      makeElement("pre", "flow-diagram-source", source),
    );
  }
}

function renderRule(rule, index) {
  const card = makeElement("article", "rule-card");
  const ruleLabel = rule.id || `Rule ${index + 1}`;
  card.append(
    makeElement("h4", "", `${ruleLabel}${rule.name ? ` — ${rule.name}` : ""}`),
  );
  if (rule.category) {
    addDetail(card, "Category", rule.category);
  }
  addDetail(
    card,
    "Condition",
    formatCondition(rule.condition),
    "condition-detail",
  );
  const actions = makeElement("ul", "rule-actions");
  for (const action of rule.actions || (rule.action ? [rule.action] : [])) {
    actions.append(
      makeElement(
        "li",
        "",
        String(action).replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase()),
      ),
    );
  }
  if (actions.childElementCount > 0) {
    const label = makeElement("p", "detail-line");
    label.append(makeElement("strong", "", "Actions"));
    card.append(label, actions);
  }
  if (rule.occurrences !== undefined) {
    addDetail(card, "Occurrences", String(rule.occurrences));
  }
  if (rule.source_node_ids?.length) {
    addDetail(card, "Source nodes", rule.source_node_ids.join(", "));
  }
  return card;
}

function renderErrorHandling(error, nodeLabels) {
  const card = makeElement("article", "error-card");
  addDetail(
    card,
    "Scope",
    nodeLabels.get(error.scope_node_id) || "TRY / CATCH block",
  );
  addDetail(card, "Strategy", humanize(error.strategy));
  const retry = error.retry;
  addDetail(
    card,
    "Retry",
    retry.enabled
      ? `Enabled, up to ${retry.max_attempts} attempts (interval ${retry.interval})`
      : "Disabled",
  );
  const actions = makeElement("ul", "error-actions");
  for (const action of error.actions || []) {
    actions.append(makeElement("li", "", humanize(action)));
  }
  const label = makeElement("p", "detail-line");
  label.append(makeElement("strong", "", "Actions"));
  if (actions.childElementCount > 0) {
    card.append(label, actions);
  } else {
    addDetail(card, "Actions", "None specified");
  }
  return card;
}

function humanize(value) {
  return String(value || "")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function normalizeWorkatoText(value) {
  return String(value || "")
    .replaceAll("____source", "Repeats over")
    .replace(/\.current_item(?=\.|$)/g, "[each item]")
    .replace(/\bunresolved value\b/gi, "value not resolved by parser")
    .replace(/\bcustomefields\b/gi, "$& (source typo)");
}

function repeatsOver(flow) {
  for (const path of [flow.source.path, flow.target.path]) {
    const currentItem = path.indexOf(".current_item");
    if (currentItem >= 0) {
      return path.slice(0, currentItem);
    }
    const sourceToken = path.indexOf("____source");
    if (sourceToken >= 0) {
      return path.slice(0, sourceToken).replace(/\.$/, "");
    }
  }
  return "—";
}

function formatCondition(condition) {
  return normalizeWorkatoText(condition).replace(/\s+(AND|OR)\s+/g, "\n$1 ");
}

function groupDataFlows(flows) {
  const groups = new Map();
  for (const flow of flows || []) {
    const targetNodeId = flow.target.node_id;
    if (!groups.has(targetNodeId)) {
      groups.set(targetNodeId, []);
    }
    groups.get(targetNodeId).push(flow);
  }
  return groups;
}

function renderDataFlowGroup(targetNodeId, flows, nodeLabels) {
  const target = nodeLabels.get(targetNodeId) || "Integration step";
  const sourceLabels = [];
  for (const flow of flows) {
    const source = nodeLabels.get(flow.source.node_id) || "Integration step";
    if (source !== target && !sourceLabels.includes(source)) {
      sourceLabels.push(source);
    }
  }

  const title = sourceLabels.length > 0
    ? `${sourceLabels.join(" + ")} → ${target}`
    : target;
  const section = makeElement("details", "data-flow-group mapping-detail");
  section.append(makeElement("summary", "data-flow-group-title", title));

  const tableWrapper = makeElement("div", "data-flow-table-wrap");
  const table = makeElement("table", "data-flow-table");
  const head = makeElement("thead");
  const headerRow = makeElement("tr");
  for (const label of ["Source field", "Target field", "Repeats over", "Branch", "Transformation", "Occurrences", "Source nodes"]) {
    const header = makeElement("th", "", label);
    header.scope = "col";
    headerRow.append(header);
  }
  head.append(headerRow);
  const body = makeElement("tbody");

  for (const flow of flows) {
    const row = makeElement("tr");
    const sourceCell = makeElement("td");
    sourceCell.append(
      makeElement(
        "span",
        "data-flow-source-name",
        nodeLabels.get(flow.source.node_id) || "Integration step",
      ),
      makeElement("code", "", normalizeWorkatoText(flow.source.path)),
    );
    const targetCell = makeElement("td");
    targetCell.append(makeElement("code", "", normalizeWorkatoText(flow.target.path)));
    const repeatsCell = makeElement("td", "", repeatsOver(flow));
    const branchCell = makeElement(
      "td",
      "",
      flow.branch_id || "common",
    );
    const transformationCell = makeElement("td");
    transformationCell.append(
      makeElement(
        "span",
        "data-flow-transform",
        humanize(flow.transformation?.type || "unknown"),
      ),
    );
    if (flow.transformation?.expression) {
      transformationCell.append(
        makeElement("code", "", normalizeWorkatoText(flow.transformation.expression)),
      );
    }
    const occurrencesCell = makeElement("td", "", String(flow.occurrences || 1));
    const sourceNodesCell = makeElement(
      "td",
      "",
      [flow.source.node_id, flow.target.node_id].filter(Boolean).join(", "),
    );
    row.append(sourceCell, targetCell, repeatsCell, branchCell, transformationCell, occurrencesCell, sourceNodesCell);
    body.append(row);
  }

  table.append(head, body);
  tableWrapper.append(table);
  section.append(tableWrapper);
  return section;
}

function renderResponse(response) {
  const card = makeElement("article", "response-card");
  card.append(
    makeElement("h4", "", `${response.status_code} - ${response.type}`),
    makeElement("p", "", "Returns"),
  );
  const fields = makeElement("div", "response-fields");
  for (const [name, details] of Object.entries(response.body || {})) {
    const type = details && details.data_type ? ` (${details.data_type})` : "";
    fields.append(makeElement("span", "", `${name}${type}`));
  }
  if (fields.childElementCount === 0) {
    fields.append(makeElement("span", "", "No response fields specified"));
  }
  card.append(fields);
  return card;
}

function renderAiAnalysis(analysis, aiStatus, aiError) {
  const container = document.querySelector("#ai-analysis");
  container.replaceChildren();

  if (aiStatus === "unavailable") {
    container.append(
      makeElement(
        "p",
        "ai-copy",
        "AI analysis was requested but is unavailable. Deterministic documentation is still available.",
      ),
    );
    return;
  }
  if (aiStatus === "invalid_response") {
    container.append(
      makeElement(
        "p",
        "ai-copy",
        `AI analysis was rejected: ${aiError || "source citation validation failed."} Deterministic documentation is still available; retry AI analysis or disable AI for this request.`,
      ),
    );
    return;
  }
  if (aiStatus === "not_requested" || !analysis) {
    container.append(
      makeElement("p", "ai-copy", "AI analysis was not requested."),
    );
    return;
  }

  if (analysis.insights && analysis.insights.length > 0) {
    const table = makeSummaryTable(
      ["Category", "Severity", "Insight", "Source nodes"],
      analysis.insights.map((insight) => [
        insight.category,
        insight.severity,
        insight.summary,
        (insight.source_node_ids || []).join(", "),
      ]),
    );
    container.append(table);
    return;
  }
  container.append(
    makeElement(
      "p",
      "ai-copy",
      "No source-cited AI developer insights were returned.",
    ),
  );
}

function makeSummaryTable(headers, rows) {
  const wrapper = makeElement("div", "summary-table-wrap");
  const table = makeElement("table", "summary-table");
  const head = makeElement("thead");
  const headerRow = makeElement("tr");
  for (const label of headers) {
    const cell = makeElement("th", "", label);
    cell.scope = "col";
    headerRow.append(cell);
  }
  head.append(headerRow);
  const body = makeElement("tbody");
  if (!rows || rows.length === 0) {
    const row = makeElement("tr");
    const cell = makeElement(
      "td",
      "empty-state",
      "Not available from source.",
    );
    cell.colSpan = headers.length;
    row.append(cell);
    body.append(row);
  } else {
    for (const values of rows) {
      const row = makeElement("tr");
      for (const value of values) {
        row.append(makeElement("td", "", String(value ?? "Not specified")));
      }
      body.append(row);
    }
  }
  table.append(head, body);
  wrapper.append(table);
  return wrapper;
}

function renderAtAGlance(documentation) {
  const entries = Object.entries(documentation.at_a_glance || {});
  return makeSummaryTable(
    ["Property", "Value"],
    entries.length ? entries : [["Summary", "Not available from source"]],
  );
}

function renderScenarios(documentation) {
  const container = document.querySelector("#supported-scenarios");
  container.replaceChildren();
  const scenarios = documentation.scenarios || [];
  if (scenarios.length === 0) {
    container.append(
      makeElement(
        "p",
        "empty-state",
        "No multi-field routing scenarios were derived from the parsed conditions.",
      ),
    );
    return;
  }
  container.append(
    makeSummaryTable(
      ["Scenario", "Condition", "Processing path", "Source nodes"],
      scenarios.map((scenario) => [
        scenario.name,
        formatCondition(scenario.condition),
        (scenario.processing_path || []).join(" → ") || "Path not parsed",
        (scenario.source_node_ids || []).join(", "),
      ]),
    ),
  );
  if (scenarios.every((scenario) => scenario.uses_common_pipeline)) {
    container.append(
      makeElement(
        "p",
        "detail-line",
        `All ${scenarios.length} scenarios use the same parsed processing path.`,
      ),
    );
  }
}

function renderKeyTransformations(documentation) {
  const container = document.querySelector("#key-transformations");
  container.replaceChildren();
  const groups = documentation.transformation_groups || [];
  if (groups.length === 0) {
    container.append(
      makeElement("p", "empty-state", "No mappings were parsed from source."),
    );
    return;
  }
  const metrics = documentation.transformation_metrics || {};
  container.append(
    makeElement(
      "p",
      "detail-line",
      `${metrics.total || 0} mappings · ${metrics.unique || 0} unique`,
    ),
  );
  for (const group of groups) {
    const details = makeElement("details", "mapping-detail");
    const count = (group.items || []).reduce(
      (total, item) => total + (item.occurrences || 1),
      0,
    );
    details.append(
      makeElement(
        "summary",
        "",
        `${normalizeWorkatoText(group.name)} (${count})`,
      ),
    );
    details.append(
      makeSummaryTable(
        ["Source", "Target", "Repeats over", "Branch", "Type", "Expression", "Source nodes"],
        (group.items || []).map((item) => [
          normalizeWorkatoText(item.source_path),
          normalizeWorkatoText(item.target_path),
          normalizeWorkatoText(item.repeats_over || "—"),
          (item.branch_ids || []).join(", ") || "common",
          item.classification,
          normalizeWorkatoText(item.expression || "Direct mapping"),
          (item.source_node_ids || []).join(", "),
        ]),
      ),
    );
    container.append(details);
  }
  const hotspots = metrics.hotspots || [];
  if (hotspots.length > 0) {
    const label = makeElement("h4", "", "Transformation hotspots");
    const list = makeElement("ul", "summary-list");
    for (const item of hotspots) {
      list.append(makeElement("li", "", normalizeWorkatoText(item)));
    }
    container.append(label, list);
  }
}

function renderDocumentationGaps(documentation) {
  const container = document.querySelector("#documentation-gaps");
  container.replaceChildren();
  const gaps = documentation.documentation_gaps || [];
  if (gaps.length === 0) {
    container.append(
      makeElement("p", "empty-state", "No gaps detected by current checks."),
    );
    return;
  }
  container.append(
    makeSummaryTable(
      ["Gap", "Impact", "Affected area", "Follow-up", "Source nodes"],
      gaps.map((gap) => [
        gap.gap,
        gap.impact,
        gap.affected_area,
        gap.recommended_follow_up,
        (gap.source_node_ids || []).join(", "),
      ]),
    ),
  );
}

function renderStaticFindings(documentation) {
  const container = document.querySelector("#static-findings");
  container.replaceChildren();
  const findings = documentation.static_findings || [];
  if (findings.length === 0) {
    container.append(
      makeElement(
        "p",
        "empty-state",
        "No static mapping anomalies were detected by current checks.",
      ),
      makeElement(
        "p",
        "detail-line",
        "Heuristic checks do not prove that mappings are correct.",
      ),
    );
    return;
  }
  container.append(
    makeSummaryTable(
      ["Severity", "Category", "Potential issue", "Evidence", "Source nodes"],
      findings.map((finding) => [
        finding.severity,
        finding.category,
        finding.finding,
        normalizeWorkatoText(finding.evidence),
        (finding.source_node_ids || []).join(", "),
      ]),
    ),
    makeElement(
      "p",
      "detail-line",
      "Static-analysis heuristics are review prompts, not confirmed bugs.",
    ),
  );
}

function renderDocumentationQuality(documentation) {
  const container = document.querySelector("#documentation-quality");
  container.replaceChildren(
    makeSummaryTable(
      ["Area", "Status", "Confidence"],
      (documentation.quality || []).map((item) => [
        item.area,
        item.status,
        item.confidence,
      ]),
    ),
  );
}

function renderErrorDecision(decision) {
  const card = makeElement("article", "error-card");
  addDetail(card, "Situation", decision.situation);
  addDetail(card, "Detection", formatCondition(decision.detection));
  addDetail(card, "Behavior", normalizeWorkatoText(decision.behavior));
  addDetail(card, "Retry", normalizeWorkatoText(decision.retry));
  addDetail(card, "Final response", decision.final_response);
  addDetail(card, "Source nodes", (decision.source_node_ids || []).join(", "));
  return card;
}

function renderResults(result) {
  latestResult = result;
  const contract = result.contract;
  const documentation = result.documentation;
  const trigger = documentation.trigger;
  const dependencies = documentation.dependencies || [];
  const providerNames = new Map(
    dependencies
      .filter((dependency) => dependency.provider)
      .map((dependency) => [dependency.provider, dependency.name]),
  );
  const nodeLabels = new Map([[trigger.id, "API request"]]);
  function addNodeLabels(step) {
    if (step.type === "try" || step.type === "catch") {
      nodeLabels.set(step.node_id, "TRY / CATCH block");
    } else {
      const provider = step.provider
        ? providerNames.get(step.provider) || step.provider
        : "";
      nodeLabels.set(
        step.node_id,
        [provider, step.name || humanize(step.type)].filter(Boolean).join(" — "),
      );
    }
    for (const child of step.children || []) {
      addNodeLabels(child);
    }
  }
  for (const step of documentation.processing_flow || []) {
    addNodeLabels(step);
  }

  document.querySelector("#integration-name").textContent =
    documentation.title || contract.integration.name;
  document.querySelector("#integration-overview").textContent =
    documentation.overview || "No overview is available in the contract.";

  document.querySelector("#at-a-glance").replaceChildren(
    renderAtAGlance(documentation),
  );
  renderDocumentationQuality(documentation);
  renderScenarios(documentation);
  void renderFlowDiagram(
    documentation.scenario_diagram,
    "scenario-routing-diagram",
  );
  renderKeyTransformations(documentation);
  renderDocumentationGaps(documentation);
  renderStaticFindings(documentation);
  void renderFlowDiagram(
    documentation.architecture_diagram,
    "architecture-diagram",
  );

  const metadata = document.querySelector("#integration-metadata");
  metadata.replaceChildren();
  const metadataItems = [
    ["Platform", contract.source.platform],
    ["Version", documentation.integration.version],
    ["Status", documentation.integration.status],
    ["Concurrency", documentation.integration.concurrency],
  ];
  for (const [label, value] of metadataItems) {
    const item = makeElement("div");
    const displayValue = label === "Platform" && value
      ? `${value.charAt(0).toUpperCase()}${value.slice(1)}`
      : value;
    item.append(
      makeElement("dt", "", label),
      makeElement("dd", "", displayValue === null || displayValue === undefined ? "Not specified" : String(displayValue)),
    );
    metadata.append(item);
  }

  const triggerContent = document.querySelector("#trigger-content");
  triggerContent.replaceChildren();
  const triggerType = trigger.type.toLowerCase() === "api"
    ? "API"
    : trigger.type.replaceAll("_", " ");
  addDetail(triggerContent, "Type", triggerType);
  addDetail(
    triggerContent,
    "Provider",
    providerNames.get(trigger.provider) || trigger.provider,
  );
  addDetail(
    triggerContent,
    "Operation",
    trigger.operation
      .split("_")
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" "),
  );
  addDetail(
    triggerContent,
    "Inputs",
    trigger.inputs.length
      ? trigger.inputs.map((field) => field.name).join(", ")
      : "None specified",
  );

  displayList(
    document.querySelector("#external-dependencies"),
    dependencies.filter((dependency) => (dependency.category || "external") === "external"),
    (dependency) => makeElement("li", "", dependency.name),
    "None identified.",
  );
  displayList(
    document.querySelector("#platform-dependencies"),
    dependencies.filter((dependency) => dependency.category === "platform"),
    (dependency) => makeElement("li", "", dependency.name),
    "None identified.",
  );

  const flow = document.querySelector("#processing-flow");
  flow.replaceChildren();
  if (documentation.processing_flow.length === 0) {
    flow.append(makeElement("p", "empty-state", "No processing steps specified."));
  } else {
    const flowList = makeElement("ol", "flow-list");
    for (const step of documentation.processing_flow) {
      flowList.append(renderFlowStep(step, providerNames));
    }
    flow.append(flowList);
  }
  void renderFlowDiagram(documentation.flow_diagram);

  displayList(
    document.querySelector("#business-rules"),
    documentation.rule_summaries || documentation.business_rules,
    renderRule,
  );
  const errors = document.querySelector("#error-handling");
  errors.replaceChildren();
  const decisions = documentation.error_decisions || [];
  if (decisions.length === 0) {
    errors.append(makeElement("p", "empty-state", "No error decisions parsed."));
  } else {
    for (const decision of decisions) {
      errors.append(renderErrorDecision(decision));
    }
  }
  if ((documentation.error_handling || []).length > 0) {
    const retryDetails = makeElement("details", "disclosure");
    retryDetails.append(makeElement("summary", "", "Retry policy details"));
    for (const error of documentation.error_handling) {
      retryDetails.append(renderErrorHandling(error, nodeLabels));
    }
    errors.append(retryDetails);
  }
  const dataFlows = document.querySelector("#data-flows");
  dataFlows.replaceChildren();
  const dataFlowGroups = groupDataFlows(documentation.data_flows);
  if (dataFlowGroups.size === 0) {
    dataFlows.append(
      makeElement("p", "empty-state", "Not specified in source contract."),
    );
  } else {
    for (const [targetNodeId, flows] of dataFlowGroups) {
      dataFlows.append(
        renderDataFlowGroup(targetNodeId, flows, nodeLabels),
      );
    }
  }
  displayList(
    document.querySelector("#responses"),
    documentation.responses,
    renderResponse,
  );

  const aiStatus = document.querySelector("#ai-status");
  aiStatus.className = `status-pill ${result.ai_status.replace("_", "-")}`;
  aiStatus.textContent = {
    completed: "AI analysis complete",
    unavailable: "AI unavailable",
    not_requested: "AI not requested",
    invalid_response: "AI response rejected",
  }[result.ai_status] || result.ai_status;
  renderAiAnalysis(result.analysis, result.ai_status, result.ai_error);
  results.hidden = false;
}

downloadMarkdownButton.addEventListener("click", () => {
  downloadResult("markdown");
});

downloadJsonButton.addEventListener("click", () => {
  downloadResult("json");
});

function getApiError(payload, status) {
  const detail = payload && payload.detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => {
      const location = Array.isArray(item.loc) ? item.loc.join(".") : "request";
      return `${location}: ${item.msg || "Invalid value"}`;
    });
    return messages.join("; ");
  }
  return `The API returned an error (${status}).`;
}

recipeInput.addEventListener("change", () => {
  selectFile(recipeInput.files && recipeInput.files[0]);
});

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragging");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragging");
});

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragging");
  selectFile(event.dataTransfer && event.dataTransfer.files[0]);
});

analyzeButton.addEventListener("click", async () => {
  if (!selectedFile) {
    displayError("Choose a recipe JSON file first.");
    return;
  }

  analyzeButton.disabled = true;
  errorMessage.hidden = true;
  results.hidden = true;
  statusMessage.textContent = "Reading and analyzing recipe...";

  try {
    let recipe;
    try {
      recipe = JSON.parse(await selectedFile.text());
    } catch (error) {
      if (error instanceof SyntaxError) {
        throw new Error("The selected file is not valid JSON.");
      }
      throw error;
    }
    if (!recipe || typeof recipe !== "object" || Array.isArray(recipe)) {
      throw new Error("The recipe JSON must contain a top-level object.");
    }

    const response = await fetch("/analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        recipe,
        include_ai: includeAi.checked,
      }),
    });
    let payload;
    try {
      payload = await response.json();
    } catch {
      if (response.status >= 500) {
        throw new Error(
          `The server encountered an unexpected error (${response.status}). Try again later.`,
        );
      }
      throw new Error(`The API returned an invalid response (${response.status}).`);
    }
    if (!response.ok) {
      throw new Error(getApiError(payload, response.status));
    }

    renderResults(payload);
    statusMessage.textContent = "Analysis complete.";
  } catch (error) {
    displayError(error instanceof Error ? error.message : "Analysis failed. Please try again.");
  } finally {
    analyzeButton.disabled = !selectedFile;
  }
});
