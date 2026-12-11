(() => {
  "use strict";

  const RING_CIRCUMFERENCE = 2 * Math.PI * 46; // 289.0265
  const VALID_SEVERITIES = ["critical", "high", "medium", "low"];
  const FOLDER_PATHS = {
    good: "samples/good",
    bad: "samples/bad",
    messy: "samples/messy",
    demo: "demo/leaky-app"
  };
  const ALLOWED_FOLDERS = new Set(Object.keys(FOLDER_PATHS));

  const VERDICTS = {
    "BLOCK": {
      css: "at-risk",
      badge: "Blocked",
      headline: "Blocked: fix the critical issues before review"
    },
    "NEEDS REVIEW": {
      css: "attention",
      badge: "Needs review",
      headline: "Needs review: clear the high and medium findings first"
    },
    "READY FOR HUMAN REVIEW": {
      css: "healthy",
      badge: "Ready",
      headline: "Ready for human review"
    }
  };

  // Keys are finding titles from ranker.py. Anything not listed is fixed by hand.
  const FIXES = {
    "Missing README": { kinds: ["readme"] },
    "Missing .gitignore": { kinds: ["gitignore"] },
    ".env file present without .gitignore": { kinds: ["gitignore", "env-example"] }
  };

  const HUMAN_CHECKS = {
    "Code logic": [
      "Read the changed code and follow the main path from input to output.",
      "These checks look at file names, sizes and secret patterns, not at what the code does."
    ],
    "Security of the code itself": [
      "Look at how input is validated, who is allowed to do what, and which commands or queries are built from input.",
      "A pattern scan cannot see an unsafe design."
    ],
    "Code quality": [
      "Check naming, structure and error handling.",
      "A clean report says nothing about how easy the code is to maintain."
    ],
    "Whether tests pass": [
      "Run the project's own tests and read what they cover.",
      "The tool only sees whether test files exist. It never runs them."
    ],
    "What .env files contain": [
      "Open each .env file yourself and decide whether the values are real.",
      "The scan never reads .env values."
    ]
  };

  // File names come from the scanned folder, so only plain ones go into a command.
  const PLAIN_PATH = /^[A-Za-z0-9_.-]+(\/[A-Za-z0-9_.-]+)*$/;

  const SAFE_SECRETS_EXAMPLE = [
    "APP_NAME=my-project",
    "DATABASE_URL=postgres://user:password@localhost:5432/mydb",
    "API_KEY=your-api-key-here",
    "DEBUG=false"
  ].join("\n");

  const SAFE_SECRETS_STEPS = [
    "Put real values in .env (never commit it).",
    "Add .env to .gitignore.",
    "Commit .env.example with placeholder values only.",
    "If a real key was committed, run git rm --cached .env and change the key."
  ];

  let latestData = null;
  let selectedFolder = "messy";
  let isScanning = false;
  let fixedFindings = new Set();

  function formatNumber(val) {
    return typeof val === "number" && Number.isFinite(val) ? String(val) : "—";
  }

  function normalizeSeverity(sev) {
    const clean = String(sev || "").toLowerCase();
    return VALID_SEVERITIES.includes(clean) ? clean : "low";
  }

  function capitalize(str) {
    return str ? str.charAt(0).toUpperCase() + str.slice(1) : "";
  }

  function buildIconByTitle(titleText) {
    const t = String(titleText || "").toLowerCase();
    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("width", "18");
    svg.setAttribute("height", "18");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2.1");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");

    const addEl = (tag, attrs) => {
      const el = document.createElementNS(svgNS, tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      svg.appendChild(el);
    };

    if (t.includes(".env") || t.includes("secret")) {
      // Key icon
      addEl("circle", { cx: "7.5", cy: "15.5", r: "4.5" });
      addEl("path", { d: "m21 2-9.6 9.6" });
      addEl("path", { d: "m15.5 7.5 3 3L22 7l-3-3" });
    } else if (t.includes("large file")) {
      // Database icon
      addEl("ellipse", { cx: "12", cy: "5", rx: "9", ry: "3" });
      addEl("path", { d: "M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" });
      addEl("path", { d: "M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" });
    } else if (
      t.includes("readme") ||
      t.includes("licence") ||
      t.includes("license") ||
      t.includes(".gitignore") ||
      t.includes("tests")
    ) {
      // Document icon
      addEl("path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" });
      addEl("path", { d: "M14 2v6h6" });
      addEl("line", { x1: "8", y1: "13", x2: "16", y2: "13" });
      addEl("line", { x1: "8", y1: "17", x2: "13", y2: "17" });
    } else if (t.includes("link")) {
      // Link icon
      addEl("path", { d: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" });
      addEl("path", { d: "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" });
    } else {
      // Warning icon
      addEl("path", {
        d: "M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"
      });
      addEl("line", { x1: "12", y1: "9", x2: "12", y2: "13" });
      addEl("line", { x1: "12", y1: "17", x2: "12.01", y2: "17" });
    }

    return svg;
  }

  function envFolder(evidence) {
    const parts = String(evidence || "").split("/");
    parts.pop();
    const folder = parts.join("/");
    if (!folder) return "";
    return PLAIN_PATH.test(folder) && !parts.includes("..") ? folder : null;
  }

  function getFixPlan(finding, folderKey) {
    const fix = FIXES[finding && finding.title];
    const source = FOLDER_PATHS[folderKey];
    if (!fix || !source) return null;

    const name = source.split("/").pop();
    const root = `work\\${name}`;
    const targets = [];
    for (const kind of fix.kinds) {
      let target = root;
      if (kind === "env-example") {
        // The fixer reads .env at the top of the folder it is given.
        const inner = envFolder(finding.evidence);
        if (inner === null) return null;
        if (inner) target = `${root}\\${inner.replace(/\//g, "\\")}`;
      }
      targets.push(`py repocheck.py ${target} --fix ${kind}`);
    }

    return {
      copy: `Copy-Item -Recurse ${source.replace(/\//g, "\\")} ${root}`,
      preview: targets.join("\n"),
      apply: targets.map((command) => `${command} --apply`).join("\n"),
      root
    };
  }

  async function copyText(button, text, label) {
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch (_) {
      button.textContent = "Copy failed";
    }
    setTimeout(() => {
      button.textContent = label;
    }, 2000);
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function buildFixBox(finding) {
    const plan = getFixPlan(finding, selectedFolder);
    if (!plan) {
      return element("p", "fix-manual", "Manual fix, see steps");
    }

    const box = element("div", "fix-cmd-box");
    [
      ["1. Copy the folder (once)", plan.copy],
      ["2. Preview", plan.preview],
      ["3. Apply", plan.apply]
    ].forEach(([label, command]) => {
      const header = element("div", "fix-cmd-header");
      const button = element("button", "btn btn-secondary btn-sm", "Copy");
      button.type = "button";
      button.setAttribute("aria-label", `Copy: ${label}`);
      button.addEventListener("click", () => copyText(button, command, "Copy"));
      header.append(element("span", "fix-cmd-label", label), button);
      box.append(header, element("code", "fix-cmd-code fix-cmd-lines", command));
    });
    box.append(element(
      "p",
      "fix-cmd-note",
      `Run these in PowerShell from the project folder. samples/ and demo/ are shared, so the fix is made on a copy. If ${plan.root} already exists, skip step 1.`
    ));
    return box;
  }

  function hasSecretTopic(titleText) {
    const t = String(titleText || "").toLowerCase();
    return t.includes(".env") || t.includes("secret");
  }

  function projectedResult(findings) {
    const left = findings.filter((_, index) => !fixedFindings.has(index));
    const total = left.reduce((sum, item) => sum + (Number(item.score) || 0), 0);
    const has = (level) => left.some((item) => normalizeSeverity(item.severity) === level);
    let verdict = "READY FOR HUMAN REVIEW";
    if (has("critical")) verdict = "BLOCK";
    else if (has("high") || has("medium")) verdict = "NEEDS REVIEW";
    return { score: Math.max(0, 100 - 3 * total), verdict };
  }

  function updateWhatIf(findings) {
    const panel = document.getElementById("whatif-panel");
    panel.classList.toggle("hidden", findings.length === 0);
    if (findings.length === 0) return;
    const now = latestData && latestData.health_score;
    const projected = projectedResult(findings);
    document.getElementById("whatif-now").textContent = `Now: ${formatNumber(now)}/100`;
    document.getElementById("whatif-score").textContent = `If fixed: ${projected.score}/100`;
    document.getElementById("whatif-verdict").textContent = `Verdict would be: ${projected.verdict}`;
  }

  function humanHints(findings) {
    const hints = [];
    findings.forEach((item) => {
      const title = String(item.title || "");
      const evidence = String(item.evidence || "");
      if (title.startsWith(".env file")) {
        hints.push([
          `Open ${evidence} and confirm whether the values are real`,
          "Real values must be rotated; made-up ones only need to be kept out of Git."
        ]);
      } else if (title === "Possible secret in code") {
        hints.push([
          `Confirm with the owner that the key was revoked (${evidence})`,
          "Deleting the line does not revoke a key, and Git history can still hold it."
        ]);
      } else if (title === "No tests found") {
        hints.push([
          "Run the main feature by hand before approving",
          "With no test files, nothing else shows that it works."
        ]);
      } else if (title === "Skipped symlink or mapped folder") {
        hints.push([`Look inside the linked folder ${evidence}`, "The scan did not follow it."]);
      } else if (title === "Unreadable entries during scan") {
        hints.push([`Open what could not be read (${evidence})`, "It was not checked at all."]);
      }
    });
    return hints;
  }

  function renderHumanList(notChecked, findings) {
    const list = document.getElementById("human-list");
    list.replaceChildren();
    const entries = humanHints(findings).concat(notChecked.map((entry) => {
      const [what, why] = HUMAN_CHECKS[entry] ||
        ["Check this by hand.", "The scan does not cover it."];
      return [String(entry), `What to check: ${what}`, `Why: ${why}`];
    }));

    if (entries.length === 0) {
      list.appendChild(element("li", "", "—"));
      return;
    }
    entries.forEach(([heading, ...details]) => {
      const item = element("li");
      const more = element("details");
      more.appendChild(element("summary", "", heading));
      details.forEach((line) => more.appendChild(element("p", "human-detail", line)));
      item.appendChild(more);
      list.appendChild(item);
    });
  }

  function hideCompare() {
    document.getElementById("compare-panel").classList.add("hidden");
  }

  function compareColumn(name, report) {
    const column = element("div", "compare-column");
    column.append(
      element("h3", "compare-name", name),
      element("p", "compare-score", `${formatNumber(report.health_score)}/100`),
      element("p", "compare-verdict", String(report.verdict || "—"))
    );
    return column;
  }

  function compareList(heading, lines) {
    const block = element("div", "compare-list");
    const list = element("ul");
    (lines.length ? lines : ["None"]).forEach((line) => list.appendChild(element("li", "", line)));
    block.append(element("h3", "", heading), list);
    return block;
  }

  function renderCompare(name, current, good) {
    const goodTitles = new Set((good.findings || []).map((item) => item.title));
    const findings = current.findings || [];
    const only = findings
      .filter((item) => !goodTitles.has(item.title))
      .map((item) => `${item.title}: ${item.evidence}`);
    const both = [...new Set(findings
      .filter((item) => goodTitles.has(item.title))
      .map((item) => item.title))];

    const scores = element("div", "compare-scores");
    scores.append(compareColumn("good", good), compareColumn(name, current));
    document.getElementById("compare-body").replaceChildren(
      scores,
      compareList(`Only in ${name}`, only),
      compareList("In both", both)
    );
    document.getElementById("compare-panel").classList.remove("hidden");
  }

  async function fetchReport(folderName) {
    const response = await fetch(`/scan?folder=${encodeURIComponent(folderName)}`, {
      cache: "no-store"
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch (_) {
      payload = null;
    }
    if (!response.ok || (payload && typeof payload.error === "string")) {
      throw new Error(
        payload && typeof payload.error === "string" ? payload.error : `HTTP ${response.status}`
      );
    }
    if (!payload || typeof payload !== "object") {
      throw new Error("Invalid response from scanner");
    }
    return payload;
  }

  async function compareWithGood() {
    const name = selectedFolder;
    if (isScanning || name === "good" || !latestData) return;
    isScanning = true;
    hideError();
    setControlsEnabled(false, "Comparing…");
    try {
      const [good, current] = await Promise.all([fetchReport("good"), fetchReport(name)]);
      renderCompare(name, current, good);
      document.getElementById("compare-panel").scrollIntoView({ block: "nearest" });
    } catch (err) {
      showError(`Compare failed: ${errorText(err)}`);
    } finally {
      isScanning = false;
      setControlsEnabled(true);
    }
  }

  async function downloadReport() {
    const name = selectedFolder;
    const button = document.getElementById("download-btn");
    button.disabled = true;
    hideError();
    try {
      const response = await fetch(`/note?folder=${encodeURIComponent(name)}`, {
        cache: "no-store"
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const url = URL.createObjectURL(await response.blob());
      const link = element("a");
      link.href = url;
      link.download = `reposentinel-${name}.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      showError(`Download failed: ${errorText(err)}`);
    } finally {
      button.disabled = !latestData;
    }
  }

  function errorText(err) {
    // A TypeError from fetch means the server did not answer at all.
    if (err instanceof TypeError) {
      return "no answer from the server. Run py dashboard.py in the project folder.";
    }
    return err && err.message ? err.message : "Request failed";
  }

  function showError(message) {
    const banner = document.getElementById("error-banner");
    banner.textContent = message;
    banner.classList.remove("hidden");
  }

  function hideError() {
    const banner = document.getElementById("error-banner");
    banner.classList.add("hidden");
    banner.textContent = "";
  }

  function setSelectedFolderUI(folderName) {
    if (ALLOWED_FOLDERS.has(folderName)) {
      selectedFolder = folderName;
    }

    document.querySelectorAll(".folder-btn").forEach((btn) => {
      const isMatch = btn.dataset.folder === selectedFolder;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-pressed", String(isMatch));
    });
  }

  function setControlsEnabled(enabled, busyLabel = "Scanning…") {
    document.querySelectorAll(".folder-btn").forEach((btn) => {
      btn.disabled = !enabled;
    });

    const runBtn = document.getElementById("run-scan-btn");
    if (runBtn) {
      runBtn.disabled = !enabled;
      runBtn.textContent = enabled ? "Run scan" : busyLabel;
    }

    const compareBtn = document.getElementById("compare-btn");
    if (compareBtn) {
      compareBtn.disabled = !enabled || !latestData || selectedFolder === "good";
      compareBtn.title = selectedFolder === "good" ? "Pick another folder to compare" : "";
    }

    document.getElementById("download-btn").disabled = !enabled || !latestData;
    document.getElementById("copy-pr-btn").disabled = !enabled || !latestData;
  }

  function showFindingsNotice(message, variant) {
    const findingsList = document.getElementById("findings-list");
    findingsList.replaceChildren();

    const box = document.createElement("div");
    box.className = "finding-card";
    box.style.alignItems = "center";

    if (variant === "success") {
      box.style.backgroundColor = "var(--sev-low-tint)";
      box.style.borderColor = "var(--sev-low)";
      box.style.color = "var(--sev-low)";

      const check = document.createElement("span");
      check.textContent = "✓";
      check.style.fontWeight = "700";
      check.style.fontSize = "16px";
      check.setAttribute("aria-hidden", "true");

      const text = document.createElement("span");
      text.style.fontWeight = "600";
      text.textContent = message;

      box.appendChild(check);
      box.appendChild(text);
    } else if (variant === "error") {
      box.style.backgroundColor = "var(--sev-critical-tint)";
      box.style.borderColor = "var(--sev-critical)";
      box.style.color = "var(--sev-critical)";

      const text = document.createElement("span");
      text.style.fontWeight = "600";
      text.textContent = message;
      box.appendChild(text);
    } else {
      const text = document.createElement("span");
      text.className = "empty-state";
      text.style.fontWeight = "600";
      text.textContent = message;
      box.appendChild(text);
    }

    findingsList.appendChild(box);
  }

  function renderVerdictBadge(verdictRaw) {
    const badge = document.getElementById("verdict-badge");
    badge.className = "verdict-badge";

    if (typeof verdictRaw !== "string" || !verdictRaw.trim()) {
      badge.classList.add("hidden");
      badge.textContent = "—";
      return;
    }

    const normalized = verdictRaw.trim().toUpperCase();
    badge.textContent = normalized;

    if (normalized === "BLOCK") {
      badge.classList.add("block");
    } else if (normalized === "NEEDS REVIEW") {
      badge.classList.add("review");
    } else if (normalized === "READY FOR HUMAN REVIEW") {
      badge.classList.add("ready");
    } else {
      badge.classList.add("review");
    }
  }

  function render(rawData) {
    const data = rawData && typeof rawData === "object" ? rawData : {};
    latestData = data;

    // 1. Header breadcrumb, verdict badge, active sidebar button & Sample data pill
    const folderText = typeof data.folder === "string" && data.folder.trim() ? data.folder.trim() : "—";
    document.getElementById("breadcrumb").textContent = `Scans / ${folderText}`;
    renderVerdictBadge(data.verdict);

    const folderKey = Object.keys(FOLDER_PATHS).find((key) => FOLDER_PATHS[key] === folderText);
    if (folderKey) {
      setSelectedFolderUI(folderKey);
    }
    fixedFindings = new Set();
    hideCompare();

    const samplePill = document.getElementById("sample-pill");
    if (data.simulated === true) {
      samplePill.classList.remove("hidden");
    } else {
      samplePill.classList.add("hidden");
    }

    // 2. Hero health-score ring & status badge
    const hasScore = typeof data.health_score === "number" && Number.isFinite(data.health_score);
    const clampedScore = hasScore ? Math.max(0, Math.min(100, data.health_score)) : 0;

    const ringProgress = document.getElementById("ring-progress");
    const offset = hasScore
      ? RING_CIRCUMFERENCE * (1 - clampedScore / 100)
      : RING_CIRCUMFERENCE;
    ringProgress.setAttribute("stroke-dasharray", RING_CIRCUMFERENCE.toFixed(2));
    ringProgress.setAttribute("stroke-dashoffset", offset.toFixed(2));

    document.getElementById("health-score").textContent = hasScore ? String(clampedScore) : "—";
    document.getElementById("ring-aria-label").textContent = hasScore
      ? `Health score ${clampedScore} out of 100`
      : "Health score unavailable";

    const badge = document.getElementById("status-badge");
    const headline = document.getElementById("hero-headline");
    badge.className = "status-badge";

    const status = VERDICTS[data.verdict];
    if (status) {
      badge.textContent = status.badge;
      badge.classList.add(status.css);
      headline.textContent = status.headline;
    } else {
      badge.textContent = "—";
      headline.textContent = "No verdict available";
    }

    // 3. Findings sorting & severity bar
    const findings = Array.isArray(data.findings)
      ? [...data.findings].sort((a, b) => {
          const rankA = typeof a.rank === "number" ? a.rank : Number.MAX_SAFE_INTEGER;
          const rankB = typeof b.rank === "number" ? b.rank : Number.MAX_SAFE_INTEGER;
          return rankA - rankB;
        })
      : [];

    const counts = { critical: 0, high: 0, medium: 0, low: 0 };
    findings.forEach((f) => {
      counts[normalizeSeverity(f && f.severity)] += 1;
    });

    const severityBar = document.getElementById("severity-bar");
    const severityLegend = document.getElementById("severity-legend");
    severityBar.replaceChildren();
    severityLegend.replaceChildren();

    VALID_SEVERITIES.forEach((sev) => {
      const count = counts[sev];
      if (count > 0) {
        const seg = document.createElement("div");
        seg.className = `sev-bar-seg ${sev}`;
        seg.style.flexGrow = String(count);
        severityBar.appendChild(seg);
      }

      const item = document.createElement("div");
      item.className = "legend-item";

      const dot = document.createElement("span");
      dot.className = `legend-dot ${sev}`;
      dot.setAttribute("aria-hidden", "true");

      const label = document.createElement("span");
      label.textContent = `${capitalize(sev)}: ${count}`;

      item.appendChild(dot);
      item.appendChild(label);
      severityLegend.appendChild(item);
    });

    // 4. Four stat cards
    const passed = Array.isArray(data.passed) ? data.passed : [];
    document.getElementById("stat-files").textContent = formatNumber(data.files_scanned);
    document.getElementById("stat-folders").textContent = formatNumber(data.folders_opened);
    document.getElementById("stat-findings").textContent = String(findings.length);
    document.getElementById("stat-passed").textContent = String(passed.length);

    // 5. "Fix these first" cards
    const findingsList = document.getElementById("findings-list");
    findingsList.replaceChildren();

    if (findings.length === 0) {
      showFindingsNotice("No problems found by these checks", "success");
    } else {
      findings.forEach((item, index) => {
        const sev = normalizeSeverity(item.severity);
        const titleText = item.title || "Untitled finding";

        const card = document.createElement("article");
        card.className = "finding-card";

        const iconWrap = document.createElement("div");
        iconWrap.className = `finding-icon ${sev}`;
        iconWrap.appendChild(buildIconByTitle(titleText));

        const body = document.createElement("div");
        body.className = "finding-body";

        const top = document.createElement("div");
        top.className = "finding-top";

        const title = document.createElement("h3");
        title.className = "finding-title";
        title.textContent = titleText;

        const pill = document.createElement("span");
        pill.className = `sev-pill ${sev}`;
        const scoreStr = formatNumber(item.score);
        pill.textContent = `${capitalize(sev)} · ${scoreStr}`;

        top.appendChild(title);
        top.appendChild(pill);
        body.appendChild(top);

        if (item.evidence) {
          const evidence = document.createElement("code");
          evidence.className = "evidence-box";
          evidence.textContent = String(item.evidence);
          body.appendChild(evidence);
        }

        const fixLine = document.createElement("p");
        fixLine.className = "fix-line";

        const fixPrefix = document.createElement("span");
        fixPrefix.className = "fix-prefix";
        fixPrefix.textContent = "Fix:";

        const fixText = document.createTextNode(item.advice ? String(item.advice) : "—");

        fixLine.appendChild(fixPrefix);
        fixLine.appendChild(fixText);
        body.appendChild(fixLine);

        body.appendChild(buildFixBox(item));

        const markLabel = element("label", "mark-fixed");
        const mark = element("input");
        mark.type = "checkbox";
        mark.addEventListener("change", () => {
          if (mark.checked) fixedFindings.add(index);
          else fixedFindings.delete(index);
          card.classList.toggle("is-fixed", mark.checked);
          updateWhatIf(findings);
        });
        markLabel.append(mark, element("span", "", "Mark as fixed"));
        body.appendChild(markLabel);

        // Action toggles: Steps & "How to store secrets safely"
        const steps = Array.isArray(item.steps) ? item.steps : [];
        const showSecretsGuide = hasSecretTopic(titleText);

        if (steps.length > 0 || showSecretsGuide) {
          const actionRow = document.createElement("div");
          actionRow.className = "finding-actions";

          let stepsPanel = null;
          if (steps.length > 0) {
            const stepsToggleBtn = document.createElement("button");
            stepsToggleBtn.type = "button";
            stepsToggleBtn.className = "btn btn-secondary btn-sm";
            stepsToggleBtn.textContent = `Steps (${steps.length})`;
            stepsToggleBtn.setAttribute("aria-expanded", "false");

            stepsPanel = document.createElement("div");
            stepsPanel.className = "steps-panel hidden";

            const ol = document.createElement("ol");
            ol.className = "steps-list";
            steps.forEach((stepStr) => {
              const li = document.createElement("li");
              li.textContent = String(stepStr);
              ol.appendChild(li);
            });
            stepsPanel.appendChild(ol);

            stepsToggleBtn.addEventListener("click", () => {
              const isHidden = stepsPanel.classList.toggle("hidden");
              stepsToggleBtn.setAttribute("aria-expanded", String(!isHidden));
            });

            actionRow.appendChild(stepsToggleBtn);
          }

          let secretsPanel = null;
          if (showSecretsGuide) {
            const secretsBtn = document.createElement("button");
            secretsBtn.type = "button";
            secretsBtn.className = "btn btn-secondary btn-sm";
            secretsBtn.textContent = "How to store secrets safely";
            secretsBtn.setAttribute("aria-expanded", "false");

            secretsPanel = document.createElement("div");
            secretsPanel.className = "secrets-panel hidden";

            const fakeBadge = document.createElement("div");
            fakeBadge.className = "secrets-panel-badge";
            fakeBadge.textContent = "EXAMPLE ONLY - FAKE VALUES";

            const examplePre = document.createElement("pre");
            examplePre.className = "secrets-example-block";
            examplePre.textContent = SAFE_SECRETS_EXAMPLE;

            const safeOl = document.createElement("ol");
            safeOl.className = "secrets-steps-list";
            SAFE_SECRETS_STEPS.forEach((s) => {
              const li = document.createElement("li");
              li.textContent = s;
              safeOl.appendChild(li);
            });

            secretsPanel.appendChild(fakeBadge);
            secretsPanel.appendChild(examplePre);
            secretsPanel.appendChild(safeOl);

            secretsBtn.addEventListener("click", () => {
              const isHidden = secretsPanel.classList.toggle("hidden");
              secretsBtn.setAttribute("aria-expanded", String(!isHidden));
            });

            actionRow.appendChild(secretsBtn);
          }

          body.appendChild(actionRow);
          if (stepsPanel) body.appendChild(stepsPanel);
          if (secretsPanel) body.appendChild(secretsPanel);
        }

        card.appendChild(iconWrap);
        card.appendChild(body);
        findingsList.appendChild(card);
      });
    }

    document.getElementById("hero-subtext").textContent = findings.length
      ? "Fix the top finding first. The score rises as each one is cleared."
      : "No findings from these checks. A person still needs to review the code.";
    updateWhatIf(findings);

    // 6. Summary note
    const summaryEl = document.getElementById("summary-note-text");
    summaryEl.textContent =
      typeof data.summary_note === "string" && data.summary_note.trim()
        ? data.summary_note
        : "—";

    // 7. Checks list (5 rows from data.checks including tests)
    const checksList = document.getElementById("checks-list");
    checksList.replaceChildren();
    const checks = data.checks && typeof data.checks === "object" ? data.checks : {};

    const presenceRows = [
      { label: "README", value: checks.readme },
      { label: "Licence", value: checks.licence },
      { label: ".gitignore", value: checks.gitignore },
      { label: "Tests", value: checks.tests }
    ];

    presenceRows.forEach(({ label, value }) => {
      const li = document.createElement("li");
      li.className = "check-item";

      const nameSpan = document.createElement("span");
      nameSpan.textContent = label;

      const statusSpan = document.createElement("span");
      if (value === "found") {
        statusSpan.className = "check-badge pass";
        statusSpan.textContent = "✓ Found";
      } else if (value === "missing") {
        statusSpan.className = "check-badge fail";
        statusSpan.textContent = "✕ Missing";
      } else {
        statusSpan.className = "check-badge";
        statusSpan.textContent = "—";
      }

      li.appendChild(nameSpan);
      li.appendChild(statusSpan);
      checksList.appendChild(li);
    });

    // .env files tracked in Git row
    const envLi = document.createElement("li");
    envLi.className = "check-item";

    const envLabel = document.createElement("span");
    envLabel.textContent = ".env files tracked in Git";

    const envBadge = document.createElement("span");
    const envCount = checks.env_tracked;
    if (typeof envCount === "number" && Number.isFinite(envCount)) {
      if (envCount === 0) {
        envBadge.className = "check-badge pass";
        envBadge.textContent = "✓ 0";
      } else {
        envBadge.className = "check-badge fail";
        envBadge.textContent = `✕ ${envCount}`;
      }
    } else {
      envBadge.className = "check-badge";
      envBadge.textContent = "—";
    }

    envLi.appendChild(envLabel);
    envLi.appendChild(envBadge);
    checksList.appendChild(envLi);

    // 8. "Needs a human" list
    renderHumanList(Array.isArray(data.not_checked) ? data.not_checked : [], findings);
  }

  function buildPrCommentMarkdown(data) {
    const summary =
      data && typeof data.summary_note === "string" && data.summary_note.trim()
        ? data.summary_note.trim()
        : "No summary note provided.";

    const findings =
      data && Array.isArray(data.findings)
        ? [...data.findings].sort((a, b) => {
            const rankA = typeof a.rank === "number" ? a.rank : Number.MAX_SAFE_INTEGER;
            const rankB = typeof b.rank === "number" ? b.rank : Number.MAX_SAFE_INTEGER;
            return rankA - rankB;
          })
        : [];

    const lines = [summary, ""];

    if (findings.length === 0) {
      lines.push("1. No findings reported.");
    } else {
      findings.forEach((f, idx) => {
        const title = f.title || "Untitled finding";
        const sev = normalizeSeverity(f.severity);
        const advice = f.advice || "No advice provided.";
        lines.push(`${idx + 1}. **${title}** (${sev}) — ${advice}`);
      });
    }

    return lines.join("\n");
  }

  // A failed scan must not leave the previous folder's results on screen.
  function clearDashboard(message) {
    render({});
    latestData = null;
    document.getElementById("breadcrumb").textContent = `Scans / ${FOLDER_PATHS[selectedFolder]}`;
    document.getElementById("stat-findings").textContent = "—";
    document.getElementById("stat-passed").textContent = "—";
    document.getElementById("hero-subtext").textContent = "Run the scan again once the problem is fixed.";
    showFindingsNotice(message, "error");
  }

  async function scanFolder(folderName) {
    if (isScanning || !ALLOWED_FOLDERS.has(folderName)) {
      return;
    }

    isScanning = true;
    setSelectedFolderUI(folderName);
    document.getElementById("breadcrumb").textContent = `Scans / ${FOLDER_PATHS[folderName]}`;
    hideError();
    hideCompare();
    showFindingsNotice("Scanning…", "loading");
    setControlsEnabled(false);

    try {
      render(await fetchReport(folderName));
    } catch (err) {
      const message = `Scan failed: ${errorText(err)}`;
      clearDashboard(message);
      showError(message);
    } finally {
      isScanning = false;
      setControlsEnabled(true);
      setSelectedFolderUI(selectedFolder);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const hostedBanner = document.getElementById("hosted-banner");
    if (hostedBanner) {
      const host = window.location.hostname;
      const isLocal = host === "127.0.0.1" || host === "localhost" || host === "::1" || host === "";
      hostedBanner.classList.toggle("hidden", isLocal);
    }

    document.querySelectorAll(".folder-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const folder = btn.dataset.folder;
        if (folder) {
          scanFolder(folder);
        }
      });
    });

    const runBtn = document.getElementById("run-scan-btn");
    runBtn.addEventListener("click", () => {
      scanFolder(selectedFolder);
    });

    const compareBtn = document.getElementById("compare-btn");
    compareBtn.addEventListener("click", compareWithGood);
    document.getElementById("download-btn").addEventListener("click", downloadReport);
    document.getElementById("compare-close").addEventListener("click", hideCompare);

    document.querySelectorAll(".nav-link").forEach((link) => {
      link.addEventListener("click", () => {
        document.querySelectorAll(".nav-link").forEach((other) => {
          other.classList.toggle("active", other === link);
        });
      });
    });

    const copyBtn = document.getElementById("copy-pr-btn");
    copyBtn.addEventListener("click", async () => {
      if (!latestData) return;
      const markdown = buildPrCommentMarkdown(latestData);
      try {
        await navigator.clipboard.writeText(markdown);
        copyBtn.textContent = "Copied";
      } catch (_) {
        copyBtn.textContent = "Copy failed";
      }
      setTimeout(() => {
        copyBtn.textContent = "Copy as PR comment";
      }, 2000);
    });

    // Show a real scan from the start rather than the static sample file.
    scanFolder(selectedFolder);
  });

  window.render = render;
})();