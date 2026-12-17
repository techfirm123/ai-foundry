import { useState } from "react";

import AgentExecutionConsole from "./AgentExecutionConsole";
import AgentLaboratory from "./AgentLaboratory";

import "./AgentWorkspace.css";

type AgentWorkspaceTab = "design" | "execute";

function AgentWorkspace() {
  const [activeTab, setActiveTab] = useState<AgentWorkspaceTab>("design");
  const [hasOpenedConsole, setHasOpenedConsole] = useState(false);

  function openConsole() {
    setHasOpenedConsole(true);
    setActiveTab("execute");
  }

  return (
    <section className="agent-workspace">
      <nav
        className="agent-workspace-tabs"
        role="tablist"
        aria-label="Agent workspace"
      >
        <button
          className={activeTab === "design" ? "active" : ""}
          type="button"
          role="tab"
          aria-selected={activeTab === "design"}
          onClick={() => setActiveTab("design")}
        >
          <span>◎</span>
          Design Agents
        </button>

        <button
          className={activeTab === "execute" ? "active" : ""}
          type="button"
          role="tab"
          aria-selected={activeTab === "execute"}
          onClick={openConsole}
        >
          <span>▷</span>
          Execution Console
        </button>
      </nav>

      <div hidden={activeTab !== "design"}>
        <AgentLaboratory />
      </div>

      {hasOpenedConsole && (
        <div hidden={activeTab !== "execute"}>
          <AgentExecutionConsole />
        </div>
      )}
    </section>
  );
}

export default AgentWorkspace;