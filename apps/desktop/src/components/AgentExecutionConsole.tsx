import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  cancelAgentExecutionStream,
  createAgentExecutionStreamId,
  getAgentExecution,
  streamAgentExecution,
  type AgentExecution,
  type AgentExecutionEvent,
  type AgentExecutionState,
  type AgentExecutionStreamMessage,
} from "../lib/agent-executions";

import { listAgents, type AgentDefinition } from "../lib/agents";

import "./AgentExecutionConsole.css";

type ConsoleState = AgentExecutionState | "idle" | "starting";

function getErrorMessage(error: unknown): string {
  if (typeof error === "string") {
    return error;
  }

  if (error instanceof Error) {
    return error.message;
  }

  if (typeof error === "object" && error !== null && "message" in error) {
    const message = (error as { message?: unknown }).message;

    if (typeof message === "string") {
      return message;
    }
  }

  return "An unexpected error occurred.";
}

function stateLabel(state: ConsoleState): string {
  const labels: Record<ConsoleState, string> = {
    idle: "READY",
    starting: "STARTING",
    queued: "QUEUED",
    preparing: "PREPARING",
    running: "RUNNING",
    awaiting_approval: "AWAITING APPROVAL",
    completed: "COMPLETED",
    failed: "FAILED",
    cancelled: "CANCELLED",
  };

  return labels[state];
}

function eventLabel(event: AgentExecutionEvent): string {
  switch (event.event) {
    case "run_started":
      return "Execution created";
    case "state_changed":
      return `State changed${event.state ? ` · ${stateLabel(event.state)}` : ""}`;
    case "message_delta":
      return "Response generated";
    case "approval_required":
      return "Approval requested";
    case "tool_started":
      return `Tool started · ${event.tool_id ?? "Unknown tool"}`;
    case "tool_completed":
      return `Tool completed · ${event.tool_id ?? "Unknown tool"}`;
    case "run_completed":
      return "Execution completed";
    case "run_failed":
      return "Execution failed";
    case "run_cancelled":
      return "Execution cancelled";
  }
}

function formatTime(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

function formatDateTime(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Unknown";
  }

  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function AgentExecutionConsole() {
  const [agents, setAgents] = useState<AgentDefinition[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState("");

  const [prompt, setPrompt] = useState("");
  const [response, setResponse] = useState("");
  const [events, setEvents] = useState<AgentExecutionEvent[]>([]);

  const [execution, setExecution] = useState<AgentExecution | null>(null);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const [executionState, setExecutionState] =
    useState<ConsoleState>("idle");

  const [isLoadingAgents, setIsLoadingAgents] = useState(true);
  const [isRefreshingAgents, setIsRefreshingAgents] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);

  const [agentError, setAgentError] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const activeStreamIdRef = useRef<string | null>(null);
  const executionIdRef = useRef<string | null>(null);

  const selectedAgent = useMemo(
    () => agents.find((agent) => agent.agent_id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  const loadActiveAgents = useCallback(async (showRefresh = false) => {
    if (showRefresh) {
      setIsRefreshingAgents(true);
    } else {
      setIsLoadingAgents(true);
    }

    setAgentError(null);

    try {
      const activeAgents = await listAgents({
        status: "active",
        limit: 200,
        offset: 0,
      });

      setAgents(activeAgents);

      setSelectedAgentId((current) => {
        if (activeAgents.some((agent) => agent.agent_id === current)) {
          return current;
        }

        return activeAgents[0]?.agent_id ?? "";
      });
    } catch (error) {
      setAgentError(getErrorMessage(error));
    } finally {
      setIsLoadingAgents(false);
      setIsRefreshingAgents(false);
    }
  }, []);

  useEffect(() => {
    void loadActiveAgents();
  }, [loadActiveAgents]);

  const refreshExecutionStatus = useCallback(async (id: string) => {
    try {
      const latest = await getAgentExecution(id);

      setExecution(latest);
      setExecutionState(latest.state);

      if (latest.error) {
        setRunError(latest.error);
      }

      return latest;
    } catch (error) {
      setStatusNotice(
        `The live stream ended, but the saved execution status could not be retrieved: ${getErrorMessage(error)}`,
      );

      return null;
    }
  }, []);

  const finishFromEvent = useCallback(
    (event: AgentExecutionEvent) => {
      const terminalStates: Partial<
        Record<AgentExecutionEvent["event"], AgentExecutionState>
      > = {
        run_completed: "completed",
        run_failed: "failed",
        run_cancelled: "cancelled",
      };

      const terminalState = terminalStates[event.event];

      if (!terminalState) {
        return;
      }

      setExecutionState(terminalState);
      setIsRunning(false);
      setIsCancelling(false);
      activeStreamIdRef.current = null;

      if (event.event === "run_failed" && event.error) {
        setRunError(event.error);
      }

      void refreshExecutionStatus(event.execution_id);
    },
    [refreshExecutionStatus],
  );

  const handleStreamMessage = useCallback(
    (message: AgentExecutionStreamMessage) => {
      if (message.kind === "error") {
        setRunError(message.message);
        setExecutionState("failed");
        setIsRunning(false);
        setIsCancelling(false);
        activeStreamIdRef.current = null;

        const currentExecutionId = executionIdRef.current;

        if (currentExecutionId) {
          void refreshExecutionStatus(currentExecutionId);
        }

        return;
      }

      if (message.kind === "cancelled") {
        setExecutionState("cancelled");
        setIsRunning(false);
        setIsCancelling(false);
        activeStreamIdRef.current = null;

        const currentExecutionId = executionIdRef.current;

        if (currentExecutionId) {
          void refreshExecutionStatus(currentExecutionId);
        } else {
          setStatusNotice("The execution stream was cancelled.");
        }

        return;
      }

      const event = message.event;

      executionIdRef.current = event.execution_id;
      setExecutionId(event.execution_id);

      setEvents((current) => [...current.slice(-199), event]);

      if (event.event === "run_started") {
        setExecutionState("queued");
      }

      if (event.event === "state_changed" && event.state) {
        setExecutionState(event.state);
      }

      if (event.event === "message_delta" && event.content) {
        setResponse((current) => current + event.content);
      }

      if (event.event === "run_failed" && event.error) {
        setRunError(event.error);
      }

      finishFromEvent(event);
    },
    [finishFromEvent, refreshExecutionStatus],
  );

  async function handleStartRun() {
    if (!selectedAgent || !prompt.trim() || isRunning) {
      return;
    }

    const streamId = createAgentExecutionStreamId();

    activeStreamIdRef.current = streamId;
    executionIdRef.current = null;

    setIsRunning(true);
    setIsCancelling(false);
    setExecutionState("starting");
    setExecution(null);
    setExecutionId(null);
    setEvents([]);
    setResponse("");
    setRunError(null);
    setStatusNotice(null);

    try {
      await streamAgentExecution({
        streamId,
        agentId: selectedAgent.agent_id,
        message: prompt.trim(),
        onMessage: handleStreamMessage,
      });
    } catch (error) {
      setRunError(getErrorMessage(error));
      setExecutionState("failed");
      setIsRunning(false);
      setIsCancelling(false);
      activeStreamIdRef.current = null;
    }
  }

  async function handleCancelRun() {
    const streamId = activeStreamIdRef.current;

    if (!streamId || !isRunning || isCancelling) {
      return;
    }

    setIsCancelling(true);
    setRunError(null);
    setStatusNotice("Requesting cancellation…");

    try {
      const cancelled = await cancelAgentExecutionStream(streamId);

      if (!cancelled) {
        setIsCancelling(false);
        setStatusNotice(
          "The stream is no longer active. Checking the persisted execution status.",
        );

        const currentExecutionId = executionIdRef.current;

        if (currentExecutionId) {
          await refreshExecutionStatus(currentExecutionId);
        }
      }
    } catch (error) {
      setIsCancelling(false);
      setRunError(getErrorMessage(error));
    }
  }

  const canRun =
    Boolean(selectedAgent) &&
    prompt.trim().length > 0 &&
    !isRunning &&
    !isLoadingAgents;

  return (
    <section className="agent-run">
      <div className="agent-run-heading">
        <div>
          <div className="agent-run-eyebrow">
            <span />
            AGENT ENGINEERING
          </div>
          <h1>Execution Console</h1>
          <p>
            Give an active agent a task, follow its live response and inspect
            the execution lifecycle.
          </p>
        </div>

        <button
          className="agent-run-secondary-button"
          type="button"
          onClick={() => void loadActiveAgents(true)}
          disabled={isLoadingAgents || isRefreshingAgents || isRunning}
        >
          <span aria-hidden="true">↻</span>
          {isRefreshingAgents ? "Refreshing…" : "Refresh agents"}
        </button>
      </div>

      <section className="agent-run-selection">
        <div className="agent-run-selection-icon">◎</div>

        <div className="agent-run-selection-field">
          <label htmlFor="execution-agent-selection">ACTIVE AGENT</label>
          <select
            id="execution-agent-selection"
            value={selectedAgentId}
            onChange={(event) => setSelectedAgentId(event.currentTarget.value)}
            disabled={isLoadingAgents || isRunning || agents.length === 0}
          >
            {agents.length === 0 && (
              <option value="">
                {isLoadingAgents
                  ? "Loading active agents…"
                  : "No active agents available"}
              </option>
            )}

            {agents.map((agent) => (
              <option key={agent.agent_id} value={agent.agent_id}>
                {agent.name}
              </option>
            ))}
          </select>

          <small>
            {selectedAgent
              ? `${selectedAgent.model.provider_id} · ${selectedAgent.model.model}`
              : "Activate an agent in Design Agents before running it."}
          </small>
        </div>

        <span className="agent-run-active-badge">
          <span />
          ACTIVE ONLY
        </span>
      </section>

      {agentError && (
        <div className="agent-run-alert" role="alert">
          <strong>Could not load active agents</strong>
          <span>{agentError}</span>
        </div>
      )}

      {agents.length === 0 && !isLoadingAgents && !agentError && (
        <div className="agent-run-empty">
          <div className="agent-run-empty-icon">◎</div>
          <span>NO ACTIVE AGENTS</span>
          <h2>Activate an agent to begin</h2>
          <p>
            Only active definitions can be executed. Open Design Agents,
            create or select a draft, and activate it first.
          </p>
        </div>
      )}

      <div className="agent-run-layout">
        <div className="agent-run-input-panel">
          <div className="agent-run-panel-heading">
            <div>
              <span className="agent-run-section-label">NEW EXECUTION</span>
              <h2>Give your agent a task</h2>
            </div>
            <span className="agent-run-message-limit">
              {prompt.length.toLocaleString()} / 100,000
            </span>
          </div>

          {selectedAgent && (
            <div className="agent-run-agent-summary">
              <div className="agent-run-agent-avatar">◎</div>
              <div>
                <strong>{selectedAgent.name}</strong>
                <small>
                  {selectedAgent.description || "No description provided."}
                </small>
              </div>
            </div>
          )}

          <label htmlFor="agent-run-prompt">TASK / MESSAGE</label>
          <textarea
            id="agent-run-prompt"
            rows={7}
            maxLength={100000}
            value={prompt}
            onChange={(event) => setPrompt(event.currentTarget.value)}
            placeholder="Describe what you want this agent to do. Be clear about the objective and the expected result."
            disabled={!selectedAgent || isRunning}
          />

          <div className="agent-run-input-footer">
            <span>
              The agent will use its saved instructions and model settings.
            </span>

            <div>
              {isRunning ? (
                <button
                  className="agent-run-stop-button"
                  type="button"
                  onClick={() => void handleCancelRun()}
                  disabled={isCancelling}
                >
                  {isCancelling ? "Stopping…" : "Stop execution"}
                  <span aria-hidden="true">■</span>
                </button>
              ) : (
                <button
                  className="agent-run-primary-button"
                  type="button"
                  onClick={() => void handleStartRun()}
                  disabled={!canRun}
                >
                  Run agent
                  <span aria-hidden="true">→</span>
                </button>
              )}
            </div>
          </div>

          <div className="agent-run-safety-note">
            <span>⌘</span>
            <p>
              This execution currently has no tools enabled. It can generate
              responses using its configured model, but cannot perform
              external actions.
            </p>
          </div>
        </div>

        <div className="agent-run-output-panel">
          <div className="agent-run-output-header">
            <div>
              <span className="agent-run-section-label">LIVE OUTPUT</span>
              <h2>Agent response</h2>
            </div>

            <span className={`agent-run-state ${executionState}`}>
              <span />
              {stateLabel(executionState)}
            </span>
          </div>

          {executionId && (
            <div className="agent-run-execution-meta">
              <span>EXECUTION</span>
              <code>{executionId}</code>
            </div>
          )}

          {statusNotice && (
            <div className="agent-run-status-notice" role="status">
              {statusNotice}
            </div>
          )}

          {runError && (
            <div className="agent-run-alert agent-run-alert-error" role="alert">
              <strong>Execution issue</strong>
              <span>{runError}</span>
            </div>
          )}

          <div className="agent-run-response" aria-live="polite">
            {response ? (
              <pre>{response}</pre>
            ) : isRunning ? (
              <div className="agent-run-thinking">
                <span className="agent-run-thinking-dot" />
                <span className="agent-run-thinking-dot" />
                <span className="agent-run-thinking-dot" />
                <p>Waiting for the agent response…</p>
              </div>
            ) : executionState === "completed" ? (
              <div className="agent-run-response-empty">
                The execution completed without response text.
              </div>
            ) : (
              <div className="agent-run-response-empty">
                <span>✳</span>
                <strong>Your agent's response will appear here.</strong>
                <p>
                  Select an active agent, describe a task and start an
                  execution.
                </p>
              </div>
            )}
          </div>

          {execution && (
            <div className="agent-run-persisted-status">
              <span>Saved execution status</span>
              <strong>{stateLabel(execution.state)}</strong>
              {execution.finished_at && (
                <small>Finished {formatDateTime(execution.finished_at)}</small>
              )}
            </div>
          )}
        </div>
      </div>

      <section className="agent-run-events-panel">
        <div className="agent-run-events-heading">
          <div>
            <span className="agent-run-section-label">EXECUTION TRACE</span>
            <h2>Lifecycle events</h2>
          </div>
          <span className="agent-run-event-count">
            {events.length} {events.length === 1 ? "EVENT" : "EVENTS"}
          </span>
        </div>

        {events.length === 0 ? (
          <div className="agent-run-events-empty">
            Lifecycle events will appear here when you run an agent.
          </div>
        ) : (
          <ol className="agent-run-event-list">
            {events.map((event) => (
              <li key={`${event.execution_id}-${event.sequence}`}>
                <span className="agent-run-event-sequence">
                  {String(event.sequence).padStart(2, "0")}
                </span>
                <span className="agent-run-event-marker" />
                <div className="agent-run-event-copy">
                  <strong>{eventLabel(event)}</strong>
                  {event.error && <small>{event.error}</small>}
                  {event.tool_call_id && (
                    <small>Call ID · {event.tool_call_id}</small>
                  )}
                </div>
                <time>{formatTime(event.occurred_at)}</time>
              </li>
            ))}
          </ol>
        )}
      </section>
    </section>
  );
}

export default AgentExecutionConsole;