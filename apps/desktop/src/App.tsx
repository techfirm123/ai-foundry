import { useEffect, useState } from "react";

import AgentWorkspace from "./components/AgentWorkspace"
import ModelLaboratory from "./components/ModelLaboratory";

import {
  getCoreRuntimeStatus,
  type CoreRuntimeStatus,
} from "./lib/core-runtime";

import "./App.css";

type WorkspacePage = "overview" | "models" | "agents";

const modules = [
  {
    number: "01",
    title: "Model Laboratory",
    description: "Connect providers, discover models and experiment with inference.",
    status: "AVAILABLE",
    symbol: "◈",
  },
  {
    number: "02",
    title: "Agent Laboratory",
    description: "Design agents, instructions, execution lifecycles and tools.",
    status: "AVAILABLE",
    symbol: "◎",
  },
  {
    number: "03",
    title: "Context & Memory",
    description: "Explore context construction, persistence and retrieval.",
    status: "PLANNED",
    symbol: "⌘",
  },
  {
    number: "04",
    title: "Workflow & Orchestration",
    description: "Compose sequential, parallel and multi-agent workflows.",
    status: "PLANNED",
    symbol: "⑂",
  },
  {
    number: "05",
    title: "Observability",
    description: "Understand execution traces, latency, usage and evaluations.",
    status: "PLANNED",
    symbol: "⌁",
  },
  {
    number: "06",
    title: "Application Foundry",
    description: "Turn ideas into tested, independently running applications.",
    status: "PLANNED",
    symbol: "⬡",
  },
];

type RuntimeVisualState =
  | CoreRuntimeStatus["state"]
  | "checking"
  | "unavailable";

const runtimeLabels: Record<RuntimeVisualState, string> = {
  running: "RUNNING",
  stopped: "STOPPED",
  degraded: "DEGRADED",
  checking: "CHECKING",
  unavailable: "UNAVAILABLE",
};

const runtimeHeadlines: Record<RuntimeVisualState, string> = {
  running: "Core runtime is active",
  stopped: "Core runtime is stopped",
  degraded: "Core runtime needs attention",
  checking: "Checking Core runtime",
  unavailable: "Runtime status unavailable",
};

const runtimeBadgeStyles: Record<
  RuntimeVisualState,
  { borderColor: string; color: string; backgroundColor: string }
> = {
  running: {
    borderColor: "#cde9db",
    color: "#287653",
    backgroundColor: "#f4fbf7",
  },
  stopped: {
    borderColor: "#dedfe5",
    color: "#737987",
    backgroundColor: "#f7f7f9",
  },
  degraded: {
    borderColor: "#f0dfbd",
    color: "#98621e",
    backgroundColor: "#fff9ee",
  },
  checking: {
    borderColor: "#dedcf0",
    color: "#77709e",
    backgroundColor: "#f9f8ff",
  },
  unavailable: {
    borderColor: "#f0dfbd",
    color: "#98621e",
    backgroundColor: "#fff9ee",
  },
};

const runtimeDotColors: Record<RuntimeVisualState, string> = {
  running: "#279968",
  stopped: "#9599a5",
  degraded: "#c2873a",
  checking: "#8b83da",
  unavailable: "#c2873a",
};

function App() {
  const [activePage, setActivePage] = useState<WorkspacePage>("overview");

  const [coreStatus, setCoreStatus] =
    useState<CoreRuntimeStatus | null>(null);

  const [statusUnavailable, setStatusUnavailable] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    const refreshStatus = async () => {
      try {
        const status = await getCoreRuntimeStatus();

        if (!active) {
          return;
        }

        setCoreStatus(status);
        setStatusUnavailable(false);
      } catch {
        if (!active) {
          return;
        }

        setStatusUnavailable(true);
      } finally {
        if (active) {
          timer = window.setTimeout(() => {
            void refreshStatus();
          }, 5000);
        }
      }
    };

    void refreshStatus();

    return () => {
      active = false;

      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, []);

  const runtimeVisualState: RuntimeVisualState = statusUnavailable
    ? "unavailable"
    : (coreStatus?.state ?? "checking");

  const runtimeMessage = statusUnavailable
    ? "Unable to retrieve runtime status from the desktop application."
    : (coreStatus?.message ?? "Checking the managed local runtime.");

  const pageLabels: Record<WorkspacePage, string> = {
    overview: "OVERVIEW",
    models: "MODEL LABORATORY",
    agents: "AGENT LABORATORY",
  };

  const topbarLabels: Record<WorkspacePage, string> = {
    overview: "FOUNDATION PHASE",
    models: "LOCAL INFERENCE",
    agents: "AGENT ENGINEERING",
  };

  return (
    <main className="foundry-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-symbol">F</div>
          <div className="brand-copy">
            <span className="brand-name">AI FOUNDRY</span>
            <span className="brand-caption">ENGINEERING WORKSPACE</span>
          </div>
        </div>

        <div className="sidebar-section-label">WORKSPACE</div>

        <nav className="navigation" aria-label="Main navigation">
          <button
            className={`nav-item ${activePage === "overview" ? "active" : ""}`}
            type="button"
            aria-current={activePage === "overview" ? "page" : undefined}
            onClick={() => setActivePage("overview")}
          >
            <span className="nav-symbol">◫</span>
            Overview
          </button>

          <button
            className={`nav-item ${activePage === "models" ? "active" : ""}`}
            type="button"
            aria-current={activePage === "models" ? "page" : undefined}
            onClick={() => setActivePage("models")}
          >
            <span className="nav-symbol">◈</span>
            Model Laboratory
          </button>

          <button
            className={`nav-item ${activePage === "agents" ? "active" : ""}`}
            type="button"
            aria-current={activePage === "agents" ? "page" : undefined}
            onClick={() => setActivePage("agents")}
          >
            <span className="nav-symbol">◎</span>
            Agent Laboratory
          </button>

          <button className="nav-item" type="button" disabled>
            <span className="nav-symbol">⌘</span>
            Context & Memory
            <span className="nav-lock">·</span>
          </button>

          <button className="nav-item" type="button" disabled>
            <span className="nav-symbol">⑂</span>
            Workflows
            <span className="nav-lock">·</span>
          </button>

          <button className="nav-item" type="button" disabled>
            <span className="nav-symbol">⌁</span>
            Observability
            <span className="nav-lock">·</span>
          </button>
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-indicator">
            <span className="indicator-dot" />
            LOCAL-FIRST WORKSPACE
          </div>
          <div className="sidebar-version">AI Foundry · v0.1.0</div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <div className="breadcrumb">
            WORKSPACE <span>/</span> {pageLabels[activePage]}
          </div>

          <div className="topbar-status">
            <span className="status-dot" />
            {topbarLabels[activePage]}
          </div>
        </header>

        <div className="workspace-content">
          {activePage === "overview" ? (
            <>
              <section className="hero">
                <div className="eyebrow">
                  <span className="eyebrow-line" />
                  PERSONAL AI ENGINEERING PLATFORM
                </div>

                <h1>
                  Build with intelligence.
                  <br />
                  <span>Understand every layer.</span>
                </h1>

                <p className="hero-description">
                  Your engineering environment for exploring models, building
                  intelligent systems and turning ideas into working
                  applications.
                </p>

                <div className="hero-meta">
                  <div className="phase-indicator">
                    <span className="phase-dot" />
                    FOUNDATION MILESTONE
                  </div>
                  <span className="meta-divider" />
                  <span className="meta-text">LOCAL DEVELOPMENT</span>
                </div>
              </section>

              <section className="modules-section">
                <div className="section-heading">
                  <div>
                    <div className="section-kicker">THE PLATFORM</div>
                    <h2>Engineering modules</h2>
                  </div>
                  <span className="module-count">06 MODULES</span>
                </div>

                <div className="module-grid">
                  {modules.map((module) => (
                    <article className="module-card" key={module.number}>
                      <div className="module-card-top">
                        <span className="module-symbol">{module.symbol}</span>
                        <span className="module-number">{module.number}</span>
                      </div>

                      <h3>{module.title}</h3>
                      <p>{module.description}</p>

                      <div className="module-card-bottom">
                        <span className="module-status">{module.status}</span>
                        <span className="module-arrow">↗</span>
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              <section className="runtime-panel">
                <div className="runtime-icon">⌘</div>

                <div className="runtime-copy">
                  <span className="runtime-label">FOUNDRY CORE</span>
                  <strong>{runtimeHeadlines[runtimeVisualState]}</strong>
                  <p>{runtimeMessage}</p>
                </div>

                <span
                  className="runtime-state"
                  style={runtimeBadgeStyles[runtimeVisualState]}
                  aria-live="polite"
                >
                  <span
                    aria-hidden="true"
                    style={{
                      display: "inline-block",
                      width: 6,
                      height: 6,
                      marginRight: 7,
                      borderRadius: "50%",
                      backgroundColor: runtimeDotColors[runtimeVisualState],
                    }}
                  />
                  {runtimeLabels[runtimeVisualState]}
                </span>
              </section>
            </>
          ) : activePage === "models" ? (
            <ModelLaboratory />
          ) : (
            <AgentWorkspace />
          )}

          <footer className="workspace-footer">
            <span>BUILD ANYTHING. UNDERSTAND EVERYTHING.</span>
            <span>AI FOUNDRY © 2026</span>
          </footer>
        </div>
      </section>
    </main>
  );
}

export default App;