import { useEffect, useState } from "react";

import { ApiError, getHealth, type HealthResponse } from "./lib/api";

type RuntimeState =
  | { status: "checking" }
  | { status: "connected"; health: HealthResponse }
  | { status: "disconnected"; message: string };

function App() {
  const [runtime, setRuntime] = useState<RuntimeState>({
    status: "checking",
  });

  async function checkRuntime() {
    setRuntime({ status: "checking" });

    try {
      const health = await getHealth();
      setRuntime({ status: "connected", health });
    } catch (error) {
      setRuntime({
        status: "disconnected",
        message:
          error instanceof ApiError ? error.message : "An unexpected runtime error occurred.",
      });
    }
  }

  useEffect(() => {
    void checkRuntime();
  }, []);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">F</div>
          <span>AI FOUNDRY</span>
        </div>

        <div className="topbar-right">
          <span className="environment-label">LOCAL ENVIRONMENT</span>
          <span className="version-label">FOUNDATION 0.1</span>
        </div>
      </header>

      <section className="hero">
        <div className="eyebrow">
          <span className="eyebrow-line" />
          YOUR PERSONAL AI ENGINEERING PLATFORM
        </div>

        <h1>
          Build anything.
          <br />
          <span>Understand everything.</span>
        </h1>

        <p className="hero-description">
          One foundation to explore intelligence, engineer AI systems and bring your ideas to life.
        </p>

        <div className="runtime-panel">
          <div className="panel-header">
            <div>
              <span className="panel-kicker">SYSTEM STATUS</span>
              <h2>Runtime connection</h2>
            </div>

            <div
              className={`status-indicator ${
                runtime.status === "connected"
                  ? "status-connected"
                  : runtime.status === "disconnected"
                    ? "status-disconnected"
                    : "status-checking"
              }`}
            >
              <span className="status-dot" />
              {runtime.status === "connected"
                ? "CONNECTED"
                : runtime.status === "disconnected"
                  ? "DISCONNECTED"
                  : "CHECKING"}
            </div>
          </div>

          <div className="runtime-details">
            <div className="runtime-detail">
              <span className="detail-label">SERVICE</span>
              <strong>
                {runtime.status === "connected" ? runtime.health.service : "Foundry Runtime"}
              </strong>
            </div>

            <div className="runtime-detail">
              <span className="detail-label">VERSION</span>
              <strong>{runtime.status === "connected" ? runtime.health.version : "—"}</strong>
            </div>

            <div className="runtime-detail">
              <span className="detail-label">EXECUTION</span>
              <strong>LOCAL</strong>
            </div>
          </div>

          {runtime.status === "disconnected" && (
            <p className="error-message" role="alert">
              {runtime.message}
            </p>
          )}

          {runtime.status === "connected" && (
            <p className="success-message" role="status">
              Your local engineering runtime is operational.
            </p>
          )}

          <button
            className="refresh-button"
            onClick={() => void checkRuntime()}
            disabled={runtime.status === "checking"}
            type="button"
          >
            {runtime.status === "checking" ? "Checking runtime..." : "Refresh connection"}
            <span aria-hidden="true">↗</span>
          </button>
        </div>
      </section>

      <footer className="footer">
        <span>AI FOUNDRY</span>
        <span>BUILD ANYTHING. UNDERSTAND EVERYTHING.</span>
      </footer>
    </main>
  );
}

export default App;
