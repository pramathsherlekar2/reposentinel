(() => {
  "use strict";

  const RING_CIRCUMFERENCE = 2 * Math.PI * 46; // 289.0265
  const VALID_SEVERITIES = ["critical", "high", "medium", "low"];
  const ALLOWED_FOLDERS = new Set(["good", "bad", "messy"]);

  let latestData = null;
  let selectedFolder = "messy";
  let isScanning = false;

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

  function buildSeverityIcon(severity) {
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

    if (severity === "critical") {
      addEl("circle", { cx: "7.5", cy: "15.5", r: "4.5" });
      addEl("path", { d: "m21 2-9.6 9.6" });
      addEl("path", { d: "m15.5 7.5 3 3L22 7l-3-3" });
    } else if (severity === "high") {
      addEl("ellipse", { cx: "12", cy: "5", rx: "9", ry: "3" });
      addEl("path", { d: "M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" });
      addEl("path", { d: "M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" });
    } else if (severity === "medium") {
      addEl("path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" });
      addEl("path", { d: "M14 2v6h6" });
    } else {
      addEl("path", { d: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" });
      addEl("path", { d: "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" });
    }

    return svg;
  }

  function setSelectedFolderUI(folderName) {
    if (ALLOWED_FOLDERS.has(folderName)) {
      selectedFolder = folderName;
    }

    document.querySelectorAll(".folder-btn").forEach((btn) => {
      const isMatch = btn.dataset.folder === selectedFolder;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-pressed", String(isMatch));
      if (isMatch) {
        btn.style.backgroundColor = "var(--mint)";
        btn.style.color = "var(--plum)";
        btn.style.borderColor = "var(--mint)";
        btn.style.fontWeight = "600";
        btn.style.opacity = "1";
      } else {
        btn.style.backgroundColor = "";
        btn.style.color = "";
        btn.style.borderColor = "";
        btn.style.fontWeight = "";
        btn.style.opacity = "";
      }
    });
  }

  function setControlsEnabled(enabled) {
    document.querySelectorAll(".folder-btn").forEach((btn) => {
      btn.disabled = !enabled;
      btn.style.cursor = enabled ? "pointer" : "not-allowed";
      if (!enabled) {
        btn.style.opacity = "0.65";
      } else if (btn.dataset.folder !== selectedFolder) {
        btn.style.opacity = "0.95";
      }
    });

    const runBtn = document.getElementById("run-scan-btn");
    if (runBtn) {
      runBtn.disabled = !enabled;
      runBtn.textContent = enabled ? "Run scan" : "Scanning…";
    }

    const compareBtn = document.getElementById("compare-btn");
    if (compareBtn) {
      compareBtn.disabled = !enabled;
    }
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

  function render(rawData) {
    const data = rawData && typeof rawData === "object" ? rawData : {};
    latestData = data;

    // 1. Header breadcrumb, active sidebar button & Sample data pill
    const folderText = typeof data.folder === "string" && data.folder.trim() ? data.folder.trim() : "—";
    document.getElementById("breadcrumb").textContent = `Scans / ${folderText}`;

    const shortFolder = folderText.split("/").pop();
    if (ALLOWED_FOLDERS.has(shortFolder)) {
      setSelectedFolderUI(shortFolder);
    }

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

    if (!hasScore) {
      badge.textContent = "—";
      headline.textContent = "No health score available";
    } else if (clampedScore >= 80) {
      badge.textContent = "Healthy";
      badge.classList.add("healthy");
      headline.textContent = "Repository is in good shape for handoff";
    } else if (clampedScore >= 50) {
      badge.textContent = "Needs attention";
      badge.classList.add("attention");
      headline.textContent = "Some issues need review before handoff";
    } else {
      badge.textContent = "At risk";
      badge.classList.add("at-risk");
      headline.textContent = "High-risk issues block a safe handoff";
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
      showFindingsNotice("No problems found", "success");
    } else {
      findings.forEach((item) => {
        const sev = normalizeSeverity(item.severity);

        const card = document.createElement("article");
        card.className = "finding-card";

        const iconWrap = document.createElement("div");
        iconWrap.className = `finding-icon ${sev}`;
        iconWrap.appendChild(buildSeverityIcon(sev));

        const body = document.createElement("div");
        body.className = "finding-body";

        const top = document.createElement("div");
        top.className = "finding-top";

        const title = document.createElement("h3");
        title.className = "finding-title";
        title.textContent = item.title || "Untitled finding";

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

        card.appendChild(iconWrap);
        card.appendChild(body);
        findingsList.appendChild(card);
      });
    }

    // 6. Summary note
    const summaryEl = document.getElementById("summary-note-text");
    summaryEl.textContent =
      typeof data.summary_note === "string" && data.summary_note.trim()
        ? data.summary_note
        : "—";

    // 7. Checks list (4 rows from data.checks)
    const checksList = document.getElementById("checks-list");
    checksList.replaceChildren();
    const checks = data.checks && typeof data.checks === "object" ? data.checks : {};

    const presenceRows = [
      { label: "README", value: checks.readme },
      { label: "Licence", value: checks.licence },
      { label: ".gitignore", value: checks.gitignore }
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

    // 4th row: .env files tracked in Git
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
    const humanList = document.getElementById("human-list");
    humanList.replaceChildren();
    const notChecked = Array.isArray(data.not_checked) ? data.not_checked : [];

    if (notChecked.length === 0) {
      const emptyHuman = document.createElement("li");
      emptyHuman.textContent = "—";
      humanList.appendChild(emptyHuman);
    } else {
      notChecked.forEach((entry) => {
        const li = document.createElement("li");
        li.textContent = String(entry);
        humanList.appendChild(li);
      });
    }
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

  function showLoadError() {
    const banner = document.getElementById("error-banner");
    banner.textContent =
      "Couldn't load data. Run python dashboard.py in the dashboard folder.";
    banner.classList.remove("hidden");
  }

  async function scanFolder(folderName) {
    if (isScanning || !ALLOWED_FOLDERS.has(folderName)) {
      return;
    }

    isScanning = true;
    setSelectedFolderUI(folderName);
    document.getElementById("breadcrumb").textContent = `Scans / samples/${folderName}`;
    showFindingsNotice("Scanning…", "loading");
    setControlsEnabled(false);

    try {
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
        const reason =
          payload && typeof payload.error === "string"
            ? payload.error
            : `HTTP ${response.status}`;
        throw new Error(reason);
      }

      if (!payload || typeof payload !== "object") {
        throw new Error("Invalid response from scanner");
      }

      const banner = document.getElementById("error-banner");
      banner.classList.add("hidden");
      banner.textContent = "";

      render(payload);
    } catch (err) {
      const message = err && err.message ? err.message : "Request failed";
      showFindingsNotice(`Scan failed: ${message}`, "error");
    } finally {
      isScanning = false;
      setControlsEnabled(true);
      setSelectedFolderUI(selectedFolder);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const folderButtons = document.querySelectorAll(".folder-btn");
    folderButtons.forEach((btn) => {
      btn.disabled = false;
      btn.removeAttribute("title");
      btn.style.cursor = "pointer";
      btn.style.opacity = "0.95";
      btn.addEventListener("click", () => {
        const folder = btn.dataset.folder;
        if (folder) {
          scanFolder(folder);
        }
      });
    });

    const runBtn = document.getElementById("run-scan-btn");
    runBtn.disabled = false;
    runBtn.addEventListener("click", () => {
      scanFolder(selectedFolder);
    });

    const compareBtn = document.getElementById("compare-btn");
    compareBtn.disabled = false;
    compareBtn.addEventListener("click", () => {
      scanFolder("good");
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

    fetch("sample.json", { cache: "no-store" })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.json();
      })
      .then((json) => {
        render(json);
      })
      .catch(() => {
        showLoadError();
      });
  });

  window.render = render;
})();