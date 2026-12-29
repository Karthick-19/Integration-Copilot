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

let selectedFile = null;
let latestResult = null;
let flowDiagramRenderId = 0;
let mermaidInitialized = false;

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
  parts.push(step.name || step.operation || step.type || "Step");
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

async function renderFlowDiagram(source) {
  const container = document.querySelector("#flow-diagram");
  const renderId = ++flowDiagramRenderId;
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
    if (!mermaidInitialized) {
      mermaidRenderer.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        flowchart: {htmlLabels: false},
      });
      mermaidInitialized = true;
    }

    const {svg} = await mermaidRenderer.render(
      `integration-flow-${renderId}`,
      source,
    );
    if (renderId !== flowDiagramRenderId) {
      return;
    }

    const renderedDiagram = makeElement("div", "flow-diagram-rendered");
    renderedDiagram.innerHTML = svg;
    container.replaceChildren(renderedDiagram);
  } catch (error) {
    if (renderId !== flowDiagramRenderId) {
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
  card.append(makeElement("h4", "", `Rule ${index + 1}`));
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

function formatCondition(condition) {
  return String(condition || "").replace(/\s+(AND|OR)\s+/g, "\n$1 ");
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
  const section = makeElement("section", "data-flow-group");
  section.append(makeElement("h4", "data-flow-group-title", title));

  const tableWrapper = makeElement("div", "data-flow-table-wrap");
  const table = makeElement("table", "data-flow-table");
  const head = makeElement("thead");
  const headerRow = makeElement("tr");
  for (const label of ["Source field", "Target field", "Transformation"]) {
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
      makeElement("code", "", flow.source.path),
    );
    const targetCell = makeElement("td");
    targetCell.append(makeElement("code", "", flow.target.path));
    const transformationCell = makeElement("td");
    transformationCell.append(
      makeElement(
        "span",
        "data-flow-transform",
        humanize(flow.transformation?.type || "unknown"),
      ),
    );
    row.append(sourceCell, targetCell, transformationCell);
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

function renderAiAnalysis(analysis, aiStatus) {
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
  if (aiStatus === "not_requested" || !analysis) {
    container.append(
      makeElement("p", "ai-copy", "AI analysis was not requested."),
    );
    return;
  }

  container.append(
    makeElement(
      "p",
      "ai-copy",
      "AI-generated commentary may be inaccurate. Verify it against the "
        + "deterministic documentation and source recipe.",
    ),
  );

  const textSections = [
    ["Summary", analysis.summary],
    ["Business purpose", analysis.business_purpose],
    ["Processing explanation", analysis.processing_explanation],
    ["Complex logic", analysis.complex_logic_explanation],
  ];
  const listSections = [
    ["Business rule explanations", analysis.business_rule_explanations],
    ["Potential risks", analysis.risks],
    ["Operational considerations", analysis.operational_considerations],
    ["Recommendations", analysis.recommendations],
  ];

  for (const [title, text] of textSections) {
    if (!text) {
      continue;
    }
    const section = makeElement("div", "ai-analysis-block");
    section.append(makeElement("h4", "", title));
    section.append(makeElement("p", "", text));
    container.append(section);
  }
  for (const [title, values] of listSections) {
    if (!values || values.length === 0) {
      continue;
    }
    const section = makeElement("div", "ai-analysis-block");
    section.append(makeElement("h4", "", title));
    const list = makeElement("ul");
    for (const value of values) {
      list.append(makeElement("li", "", value));
    }
    section.append(list);
    container.append(section);
  }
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
    documentation.business_rules,
    renderRule,
  );
  displayList(
    document.querySelector("#error-handling"),
    documentation.error_handling,
    (error) => renderErrorHandling(error, nodeLabels),
  );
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
  }[result.ai_status] || result.ai_status;
  renderAiAnalysis(result.analysis, result.ai_status);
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
