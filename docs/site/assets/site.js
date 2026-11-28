const NAV = [
  { section: "Start", items: [{ file: "index.html", title: "Documentation home" }] },
  {
    section: "Product",
    items: [{ file: "overview.html", title: "What TalentOrigin is" }],
  },
  {
    section: "Architecture",
    items: [
      { file: "architecture.html", title: "System architecture" },
      { file: "data-model.html", title: "Data model & ERD" },
      { file: "deployment.html", title: "Deployment & operations" },
    ],
  },
  {
    section: "Agentic system",
    items: [
      { file: "agents.html", title: "Agents & intelligence" },
      { file: "orchestration.html", title: "Orchestration engine" },
      { file: "workflows.html", title: "Workflows & lifecycle" },
    ],
  },
  {
    section: "Integrations & API",
    items: [
      { file: "sourcing.html", title: "Sourcing & connectors" },
      { file: "api.html", title: "API reference" },
    ],
  },
  {
    section: "User guides",
    items: [
      { file: "guides-recruiter.html", title: "Recruiter guide" },
      { file: "guides-manager.html", title: "Hiring manager guide" },
      { file: "guides-admin.html", title: "Admin & deployment guide" },
    ],
  },
  {
    section: "Security & quality",
    items: [
      { file: "security.html", title: "Security & compliance" },
      { file: "testing.html", title: "Testing & QA" },
      { file: "roadmap.html", title: "Roadmap & known gaps" },
      { file: "glossary.html", title: "Glossary" },
      { file: "troubleshooting.html", title: "Troubleshooting" },
    ],
  },
];

const ORDER = NAV.flatMap((group) => group.items);
const current = document.body.dataset.page || "index.html";

function buildSidebar() {
  const root = document.getElementById("sidebar");
  if (!root) return;
  const links = NAV.map((group) => {
    const items = group.items
      .map(
        (item) =>
          `<a href="${item.file}" class="${item.file === current ? "active" : ""}">
             <span class="dot"></span>${item.title}</a>`,
      )
      .join("");
    return `<div class="nav-section">${group.section}</div><nav class="nav">${items}</nav>`;
  }).join("");
  root.innerHTML = `
    <a class="brand" href="index.html" style="text-decoration:none;color:inherit">
      <div class="brand-mark">TO</div>
      <div><div class="brand-name">TalentOrigin</div><div class="brand-sub">Documentation</div></div>
    </a>
    <input id="navSearch" class="search" type="search" placeholder="Search documentation…" aria-label="Search documentation">
    <div id="navBody">${links}</div>
    <div class="side-foot">
      v0.2 · <a href="../README.md">README</a> · <a href="../../README.md">Repo</a><br>
      Live sourcing · HN + CSV
    </div>`;
  const search = document.getElementById("navSearch");
  search?.addEventListener("input", () => {
    const term = search.value.trim().toLowerCase();
    document.querySelectorAll("#navBody a").forEach((link) => {
      link.style.display = !term || link.textContent.toLowerCase().includes(term) ? "" : "none";
    });
    document.querySelectorAll("#navBody .nav-section").forEach((section) => {
      const list = section.nextElementSibling;
      const visible = list && [...list.querySelectorAll("a")].some((a) => a.style.display !== "none");
      section.style.display = visible ? "" : "none";
    });
  });
}

function buildChrome() {
  const entry = ORDER.find((item) => item.file === current) || ORDER[0];
  const group = NAV.find((g) => g.items.some((i) => i.file === entry.file)) || NAV[0];
  const crumb = document.getElementById("crumb");
  if (crumb) {
    crumb.innerHTML =
      entry.file === "index.html"
        ? `<b>TalentOrigin docs</b>`
        : `<a href="index.html">Docs</a> <span style="opacity:.5">/</span> ${group.section} <span style="opacity:.5">/</span> <b>${entry.title}</b>`;
  }
  document.title = entry.file === "index.html" ? "TalentOrigin — Documentation" : `${entry.title} · TalentOrigin docs`;

  const pager = document.getElementById("pager");
  if (pager) {
    const index = ORDER.findIndex((item) => item.file === current);
    const prev = index > 0 ? ORDER[index - 1] : null;
    const next = index >= 0 && index < ORDER.length - 1 ? ORDER[index + 1] : null;
    pager.innerHTML =
      (prev
        ? `<a class="prev" href="${prev.file}"><div class="dir">← Previous</div><div class="t">${prev.title}</div></a>`
        : `<span></span>`) +
      (next
        ? `<a class="next" href="${next.file}"><div class="dir">Next →</div><div class="t">${next.title}</div></a>`
        : `<span></span>`);
  }
}

function wireTheme() {
  const key = "to-docs-theme";
  const saved = localStorage.getItem(key);
  if (saved) document.documentElement.dataset.theme = saved;
  const button = document.getElementById("themeBtn");
  const paint = () => {
    if (!button) return;
    const dark = document.documentElement.dataset.theme === "dark";
    button.textContent = dark ? "☀" : "☾";
    button.title = dark ? "Switch to light docs" : "Switch to dark docs";
  };
  button?.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme === "dark";
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem(key, document.documentElement.dataset.theme);
    paint();
  });
  paint();
}

function wireMobileNav() {
  const button = document.getElementById("menuBtn");
  const sidebar = document.getElementById("sidebar");
  button?.addEventListener("click", () => sidebar?.classList.toggle("open"));
  document.addEventListener("click", (event) => {
    if (!sidebar?.classList.contains("open")) return;
    if (sidebar.contains(event.target) || button?.contains(event.target)) return;
    sidebar.classList.remove("open");
  });
}

function wireCopy() {
  document.querySelectorAll("pre").forEach((pre) => {
    const button = document.createElement("button");
    button.className = "copy";
    button.textContent = "Copy";
    button.addEventListener("click", async () => {
      const text = pre.querySelector("code")?.innerText || pre.innerText;
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = "Copied";
        setTimeout(() => (button.textContent = "Copy"), 1200);
      } catch {
        button.textContent = "Select";
      }
    });
    pre.appendChild(button);
  });
}

function wireLightbox() {
  const overlay = document.createElement("div");
  overlay.className = "lightbox";
  overlay.innerHTML = '<img alt="Expanded documentation screenshot">';
  document.body.appendChild(overlay);
  const image = overlay.querySelector("img");
  document.querySelectorAll(".shot img").forEach((img) => {
    img.style.cursor = "zoom-in";
    img.addEventListener("click", () => {
      image.src = img.src;
      overlay.classList.add("open");
    });
  });
  overlay.addEventListener("click", () => overlay.classList.remove("open"));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") overlay.classList.remove("open");
  });
}

buildSidebar();
buildChrome();
wireTheme();
wireMobileNav();
wireCopy();
wireLightbox();
