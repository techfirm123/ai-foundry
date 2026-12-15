import "./App.css";

const modules = [
  {
    number: "01",
    title: "Model Laboratory",
    description: "Connect providers, discover models and experiment with inference.",
    status: "UPCOMING",
    symbol: "◈",
  },
  {
    number: "02",
    title: "Agent Laboratory",
    description: "Design agents, instructions, execution lifecycles and tools.",
    status: "PLANNED",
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

function App() {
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
          <button className="nav-item active" type="button" aria-current="page">
            <span className="nav-symbol">◫</span>
            Overview
          </button>
          <button className="nav-item" type="button" disabled>
            <span className="nav-symbol">◈</span>
            Model Laboratory
            <span className="nav-lock">·</span>
          </button>
          <button className="nav-item" type="button" disabled>
            <span className="nav-symbol">◎</span>
            Agent Laboratory
            <span className="nav-lock">·</span>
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
            WORKSPACE <span>/</span> OVERVIEW
          </div>
          <div className="topbar-status">
            <span className="status-dot" />
            FOUNDATION PHASE
          </div>
        </header>

        <div className="workspace-content">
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
              intelligent systems and turning ideas into working applications.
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
              <strong>Independent runtime foundation</strong>
              <p>
                The Core API is being established as a separately executable
                local service. Desktop integration comes next.
              </p>
            </div>
            <span className="runtime-state">NOT CONNECTED</span>
          </section>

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