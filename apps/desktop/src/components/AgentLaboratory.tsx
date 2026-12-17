import { useEffect, useMemo, useState, type FormEvent } from "react";

import {
  DEFAULT_GENERATION_OPTIONS,
  getOllamaProviderStatus,
  listOllamaModels,
  type ModelInfo,
  type ProviderStatus,
} from "../lib/core-runtime";

import {
  activateAgent,
  archiveAgent,
  createAgent,
  listAgents,
  updateAgent,
  type AgentDefinition,
  type AgentDefinitionPayload,
  type AgentDefinitionStatus,
} from "../lib/agents";

import "./AgentLaboratory.css";

type StatusFilter = "all" | AgentDefinitionStatus;

interface AgentFormState {
  name: string;
  description: string;
  instructions: string;
  model: string;
  temperature: number;
  topP: number;
  topK: number;
  numPredict: number;
}

const EMPTY_FORM: AgentFormState = {
  name: "",
  description: "",
  instructions: "You are a helpful assistant. Follow the user's instructions carefully. Be accurate, structured and clear.",
  model: "",
  temperature: DEFAULT_GENERATION_OPTIONS.temperature,
  topP: DEFAULT_GENERATION_OPTIONS.top_p,
  topK: DEFAULT_GENERATION_OPTIONS.top_k,
  numPredict: DEFAULT_GENERATION_OPTIONS.num_predict,
};

const STATUS_FILTERS: { id: StatusFilter; label: string }[] = [
  { id: "all", label: "All agents" },
  { id: "draft", label: "Drafts" },
  { id: "active", label: "Active" },
  { id: "archived", label: "Archived" },
];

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

function formFromAgent(agent: AgentDefinition): AgentFormState {
  return {
    name: agent.name,
    description: agent.description,
    instructions: agent.instructions,
    model: agent.model.model,
    temperature: agent.model.options.temperature,
    topP: agent.model.options.top_p,
    topK: agent.model.options.top_k,
    numPredict: agent.model.options.num_predict,
  };
}

function formatDate(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Unknown";
  }

  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function statusLabel(status: AgentDefinitionStatus): string {
  return status.toUpperCase();
}

function AgentLaboratory() {
  const [agents, setAgents] = useState<AgentDefinition[]>([]);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [providerStatus, setProviderStatus] = useState<ProviderStatus | null>(
    null,
  );

  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [form, setForm] = useState<AgentFormState>(EMPTY_FORM);

  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isChangingStatus, setIsChangingStatus] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);

  const [pageError, setPageError] = useState<string | null>(null);
  const [providerError, setProviderError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selectedAgent = useMemo(
    () => agents.find((agent) => agent.agent_id === selectedAgentId) ?? null,
    [agents, selectedAgentId],
  );

  const visibleAgents = useMemo(
    () =>
      statusFilter === "all"
        ? agents
        : agents.filter((agent) => agent.status === statusFilter),
    [agents, statusFilter],
  );

  const selectedModelInfo = useMemo(
    () => models.find((model) => model.model === form.model) ?? null,
    [models, form.model],
  );

  const isArchived = selectedAgent?.status === "archived";
  const isBusy = isSaving || isChangingStatus;

  useEffect(() => {
    let active = true;

    async function loadWorkspace() {
      setIsLoading(true);
      setPageError(null);
      setProviderError(null);

      const [agentResult, modelResult, providerResult] =
        await Promise.allSettled([
          listAgents({ limit: 200, offset: 0 }),
          listOllamaModels(),
          getOllamaProviderStatus(),
        ]);

      if (!active) {
        return;
      }

      if (agentResult.status === "fulfilled") {
        const loadedAgents = agentResult.value;
        setAgents(loadedAgents);

        if (loadedAgents.length > 0) {
          setSelectedAgentId(loadedAgents[0].agent_id);
          setForm(formFromAgent(loadedAgents[0]));
        }
      } else {
        setPageError(getErrorMessage(agentResult.reason));
      }

      if (modelResult.status === "fulfilled") {
        const loadedModels = modelResult.value.models;
        setModels(loadedModels);

        setForm((current) => ({
          ...current,
          model:
            current.model ||
            loadedModels[0]?.model ||
            "",
        }));
      } else {
        setProviderError(
          `Could not load installed Ollama models: ${getErrorMessage(modelResult.reason)}`,
        );
      }

      if (providerResult.status === "fulfilled") {
        setProviderStatus(providerResult.value);
      } else {
        setProviderError((current) =>
          [
            current,
            `Could not read Ollama status: ${getErrorMessage(providerResult.reason)}`,
          ]
            .filter(Boolean)
            .join(" "),
        );
      }

      setIsLoading(false);
    }

    void loadWorkspace();

    return () => {
      active = false;
    };
  }, []);

  function selectAgent(agent: AgentDefinition) {
    setSelectedAgentId(agent.agent_id);
    setIsCreating(false);
    setForm(formFromAgent(agent));
    setConfirmArchive(false);
    setPageError(null);
    setNotice(null);
  }

  function startCreating() {
    setSelectedAgentId(null);
    setIsCreating(true);
    setForm({
      ...EMPTY_FORM,
      model: models[0]?.model ?? "",
    });
    setConfirmArchive(false);
    setPageError(null);
    setNotice(null);
  }

  function updateForm<K extends keyof AgentFormState>(
    field: K,
    value: AgentFormState[K],
  ) {
    setForm((current) => ({
      ...current,
      [field]: value,
    }));
  }

  function toPayload(): AgentDefinitionPayload {
    return {
      name: form.name.trim(),
      description: form.description.trim(),
      instructions: form.instructions.trim(),
      model: {
        provider_id: "ollama",
        model: form.model,
        options: {
          temperature: form.temperature,
          top_p: form.topP,
          top_k: form.topK,
          seed: null,
          num_predict: form.numPredict,
        },
      },
      tool_policy: selectedAgent?.tool_policy ?? {
        allowed_tool_ids: [],
        approval_mode: "require_all",
      },
    };
  }

  function applyAgentUpdate(updatedAgent: AgentDefinition) {
    setAgents((current) => {
      const exists = current.some(
        (agent) => agent.agent_id === updatedAgent.agent_id,
      );

      const next = exists
        ? current.map((agent) =>
            agent.agent_id === updatedAgent.agent_id ? updatedAgent : agent,
          )
        : [updatedAgent, ...current];

      return next.sort((left, right) =>
        right.updated_at.localeCompare(left.updated_at),
      );
    });

    setSelectedAgentId(updatedAgent.agent_id);
    setIsCreating(false);
    setForm(formFromAgent(updatedAgent));
    setConfirmArchive(false);
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!form.model) {
      setPageError("Select an installed Ollama model before saving the agent.");
      return;
    }

    setIsSaving(true);
    setPageError(null);
    setNotice(null);

    try {
      const payload = toPayload();

      const savedAgent = selectedAgent
        ? await updateAgent(selectedAgent.agent_id, {
            ...payload,
            expected_version: selectedAgent.version,
          })
        : await createAgent(payload);

      applyAgentUpdate(savedAgent);

      setNotice(
        selectedAgent
          ? "Agent definition updated. Review it and activate it when ready."
          : "Agent created as a draft. Review the configuration and activate it when ready.",
      );
    } catch (error) {
      setPageError(getErrorMessage(error));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleActivate() {
    if (!selectedAgent) {
      return;
    }

    setIsChangingStatus(true);
    setPageError(null);
    setNotice(null);

    try {
      const activatedAgent = await activateAgent(
        selectedAgent.agent_id,
        selectedAgent.version,
      );

      applyAgentUpdate(activatedAgent);
      setNotice("Agent activated and ready for the execution console milestone.");
    } catch (error) {
      setPageError(getErrorMessage(error));
    } finally {
      setIsChangingStatus(false);
    }
  }

  async function handleArchive() {
    if (!selectedAgent) {
      return;
    }

    setIsChangingStatus(true);
    setPageError(null);
    setNotice(null);

    try {
      const archivedAgent = await archiveAgent(
        selectedAgent.agent_id,
        selectedAgent.version,
      );

      applyAgentUpdate(archivedAgent);
      setNotice("Agent archived. Archived definitions are read-only.");
    } catch (error) {
      setPageError(getErrorMessage(error));
    } finally {
      setIsChangingStatus(false);
    }
  }

  async function handleRefresh() {
    setIsRefreshing(true);
    setPageError(null);

    try {
      const refreshedAgents = await listAgents({ limit: 200, offset: 0 });
      setAgents(refreshedAgents);

      const refreshedSelected = refreshedAgents.find(
        (agent) => agent.agent_id === selectedAgentId,
      );

      if (refreshedSelected) {
        setForm(formFromAgent(refreshedSelected));
      } else if (!isCreating && refreshedAgents.length > 0) {
        selectAgent(refreshedAgents[0]);
      } else if (refreshedAgents.length === 0) {
        setSelectedAgentId(null);
      }

      setNotice("Agent catalogue refreshed.");
    } catch (error) {
      setPageError(getErrorMessage(error));
    } finally {
      setIsRefreshing(false);
    }
  }

  const canSave =
    !isArchived &&
    !isBusy &&
    form.name.trim().length > 0 &&
    form.instructions.trim().length > 0 &&
    form.model.length > 0;

  return (
    <section className="agent-lab">
      <div className="agent-lab-heading">
        <div>
          <div className="agent-lab-eyebrow">
            <span className="agent-lab-eyebrow-line" />
            AGENT ENGINEERING
          </div>
          <h1>Agent Laboratory</h1>
          <p>
            Design reusable agents, define their behaviour and choose the
            models that power them.
          </p>
        </div>

        <div className="agent-lab-heading-actions">
          <button
            className="agent-lab-secondary-button"
            type="button"
            onClick={() => void handleRefresh()}
            disabled={isLoading || isRefreshing || isBusy}
          >
            <span aria-hidden="true">↻</span>
            {isRefreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            className="agent-lab-primary-button"
            type="button"
            onClick={startCreating}
            disabled={isBusy}
          >
            <span aria-hidden="true">＋</span>
            New agent
          </button>
        </div>
      </div>

      <div className="agent-lab-provider">
        <div className="agent-lab-provider-icon">◈</div>
        <div className="agent-lab-provider-copy">
          <span>MODEL PROVIDER</span>
          <strong>Ollama · Local models</strong>
          <small>
            {providerStatus?.message ??
              "Checking the local Ollama provider connection."}
          </small>
        </div>
        <span
          className={`agent-lab-provider-status ${
            providerStatus?.status === "connected" ? "connected" : "disconnected"
          }`}
        >
          <span />
          {providerStatus?.status === "connected" ? "CONNECTED" : "UNAVAILABLE"}
        </span>
      </div>

      {providerError && (
        <div className="agent-lab-alert" role="status">
          {providerError}
        </div>
      )}

      {pageError && (
        <div className="agent-lab-alert agent-lab-alert-error" role="alert">
          <strong>Something needs attention</strong>
          <span>{pageError}</span>
        </div>
      )}

      {notice && (
        <div className="agent-lab-notice" role="status">
          <span aria-hidden="true">✓</span>
          {notice}
        </div>
      )}

      <div className="agent-lab-workspace">
        <aside className="agent-lab-list-panel">
          <div className="agent-lab-list-heading">
            <div>
              <span className="agent-lab-section-label">YOUR WORKSPACE</span>
              <h2>Agent definitions</h2>
            </div>
            <span className="agent-lab-count">{agents.length}</span>
          </div>

          <div className="agent-lab-filters" role="tablist" aria-label="Filter agents">
            {STATUS_FILTERS.map((filter) => (
              <button
                className={
                  statusFilter === filter.id ? "active" : ""
                }
                type="button"
                role="tab"
                aria-selected={statusFilter === filter.id}
                key={filter.id}
                onClick={() => setStatusFilter(filter.id)}
              >
                {filter.label}
              </button>
            ))}
          </div>

          <div className="agent-lab-list" aria-live="polite">
            {isLoading ? (
              <div className="agent-lab-list-empty">
                <span className="agent-lab-loading-indicator" />
                Loading agent definitions…
              </div>
            ) : visibleAgents.length === 0 ? (
              <div className="agent-lab-list-empty">
                <span className="agent-lab-list-empty-symbol">◎</span>
                <strong>No agents here yet</strong>
                <p>
                  {statusFilter === "all"
                    ? "Create your first agent to begin building your digital workforce."
                    : `There are no ${statusFilter} agents in this workspace.`}
                </p>
                {statusFilter === "all" && (
                  <button type="button" onClick={startCreating}>
                    Create your first agent
                  </button>
                )}
              </div>
            ) : (
              visibleAgents.map((agent) => (
                <button
                  className={`agent-lab-list-item ${
                    selectedAgentId === agent.agent_id && !isCreating
                      ? "selected"
                      : ""
                  }`}
                  type="button"
                  key={agent.agent_id}
                  onClick={() => selectAgent(agent)}
                >
                  <span className="agent-lab-list-avatar">◎</span>
                  <span className="agent-lab-list-item-copy">
                    <strong>{agent.name}</strong>
                    <small>{agent.model.model}</small>
                    <span className={`agent-lab-status ${agent.status}`}>
                      <span />
                      {statusLabel(agent.status)}
                    </span>
                  </span>
                  <span className="agent-lab-list-arrow">›</span>
                </button>
              ))
            )}
          </div>

          <div className="agent-lab-list-footer">
            <span>{agents.filter((agent) => agent.status === "active").length} active</span>
            <span>{agents.filter((agent) => agent.status === "draft").length} drafts</span>
            <span>{agents.filter((agent) => agent.status === "archived").length} archived</span>
          </div>
        </aside>

        <div className="agent-lab-editor-panel">
          {isCreating || selectedAgent ? (
            <>
              <div className="agent-lab-editor-heading">
                <div>
                  <span className="agent-lab-section-label">
                    {isCreating ? "NEW DEFINITION" : "AGENT CONFIGURATION"}
                  </span>
                  <h2>{isCreating ? "Create an agent" : selectedAgent?.name}</h2>
                  <p>
                    {isCreating
                      ? "Start with a name, clear instructions and an installed model."
                      : `Last updated ${formatDate(selectedAgent!.updated_at)} · Version ${selectedAgent!.version}`}
                  </p>
                </div>

                {selectedAgent && (
                  <span className={`agent-lab-editor-status ${selectedAgent.status}`}>
                    {statusLabel(selectedAgent.status)}
                  </span>
                )}
              </div>

              <form className="agent-lab-form" onSubmit={handleSave}>
                <section className="agent-lab-form-section">
                  <div className="agent-lab-form-section-heading">
                    <span>01</span>
                    <div>
                      <h3>Identity</h3>
                      <p>Give this agent a clear purpose and identity.</p>
                    </div>
                  </div>

                  <div className="agent-lab-field">
                    <label htmlFor="agent-name">Agent name</label>
                    <input
                      id="agent-name"
                      type="text"
                      maxLength={100}
                      value={form.name}
                      onChange={(event) => updateForm("name", event.currentTarget.value)}
                      placeholder="e.g. Personal Research Specialist"
                      required
                      disabled={isArchived || isBusy}
                    />
                    <small>Use a short, recognizable name.</small>
                  </div>

                  <div className="agent-lab-field">
                    <label htmlFor="agent-description">Description <span>OPTIONAL</span></label>
                    <textarea
                      id="agent-description"
                      rows={2}
                      maxLength={1000}
                      value={form.description}
                      onChange={(event) => updateForm("description", event.currentTarget.value)}
                      placeholder="What is this agent responsible for?"
                      disabled={isArchived || isBusy}
                    />
                  </div>
                </section>

                <section className="agent-lab-form-section">
                  <div className="agent-lab-form-section-heading">
                    <span>02</span>
                    <div>
                      <h3>Behaviour and instructions</h3>
                      <p>Define how the agent should reason and respond.</p>
                    </div>
                  </div>

                  <div className="agent-lab-field">
                    <label htmlFor="agent-instructions">System instructions</label>
                    <textarea
                      id="agent-instructions"
                      className="agent-lab-instructions"
                      rows={8}
                      maxLength={50000}
                      value={form.instructions}
                      onChange={(event) => updateForm("instructions", event.currentTarget.value)}
                      placeholder="Describe the agent's role, objectives, working style, constraints and expected output."
                      required
                      disabled={isArchived || isBusy}
                    />
                    <small>
                      {form.instructions.length.toLocaleString()} / 50,000 characters
                    </small>
                  </div>
                </section>

                <section className="agent-lab-form-section">
                  <div className="agent-lab-form-section-heading">
                    <span>03</span>
                    <div>
                      <h3>Model configuration</h3>
                      <p>Choose the local model and its generation settings.</p>
                    </div>
                  </div>

                  <div className="agent-lab-field">
                    <label htmlFor="agent-model">Installed Ollama model</label>
                    <select
                      id="agent-model"
                      value={form.model}
                      onChange={(event) => updateForm("model", event.currentTarget.value)}
                      disabled={isArchived || isBusy || models.length === 0}
                      required
                    >
                      {!form.model && (
                        <option value="">
                          {models.length === 0
                            ? "No installed models available"
                            : "Select a model"}
                        </option>
                      )}

                      {form.model &&
                        !models.some((model) => model.model === form.model) && (
                          <option value={form.model}>
                            {form.model} · currently configured
                          </option>
                        )}

                      {models.map((model) => (
                        <option key={model.model} value={model.model}>
                          {model.name}
                        </option>
                      ))}
                    </select>

                    {selectedModelInfo && (
                      <small>
                        {selectedModelInfo.details?.parameter_size ?? "Model"} ·{" "}
                        {selectedModelInfo.details?.quantization_level ?? "Quantization unknown"}
                      </small>
                    )}
                  </div>

                  <div className="agent-lab-generation-grid">
                    <div className="agent-lab-field">
                      <label htmlFor="agent-temperature">Temperature</label>
                      <div className="agent-lab-number-control">
                        <input
                          id="agent-temperature"
                          type="number"
                          min="0"
                          max="2"
                          step="0.1"
                          value={form.temperature}
                          onChange={(event) => updateForm("temperature", Number(event.currentTarget.value))}
                          disabled={isArchived || isBusy}
                        />
                        <span>0–2</span>
                      </div>
                      <small>Response variability</small>
                    </div>

                    <div className="agent-lab-field">
                      <label htmlFor="agent-top-p">Top P</label>
                      <div className="agent-lab-number-control">
                        <input
                          id="agent-top-p"
                          type="number"
                          min="0.01"
                          max="1"
                          step="0.01"
                          value={form.topP}
                          onChange={(event) => updateForm("topP", Number(event.currentTarget.value))}
                          disabled={isArchived || isBusy}
                        />
                        <span>0.01–1</span>
                      </div>
                      <small>Nucleus sampling</small>
                    </div>

                    <div className="agent-lab-field">
                      <label htmlFor="agent-top-k">Top K</label>
                      <div className="agent-lab-number-control">
                        <input
                          id="agent-top-k"
                          type="number"
                          min="0"
                          max="100"
                          step="1"
                          value={form.topK}
                          onChange={(event) => updateForm("topK", Number(event.currentTarget.value))}
                          disabled={isArchived || isBusy}
                        />
                        <span>0–100</span>
                      </div>
                      <small>Candidate token pool</small>
                    </div>

                    <div className="agent-lab-field">
                      <label htmlFor="agent-num-predict">Maximum output</label>
                      <div className="agent-lab-number-control">
                        <input
                          id="agent-num-predict"
                          type="number"
                          min="1"
                          max="4096"
                          step="1"
                          value={form.numPredict}
                          onChange={(event) => updateForm("numPredict", Number(event.currentTarget.value))}
                          disabled={isArchived || isBusy}
                        />
                        <span>1–4096</span>
                      </div>
                      <small>Generated tokens</small>
                    </div>
                  </div>
                </section>

                <section className="agent-lab-policy-panel">
                  <div className="agent-lab-policy-icon">⌘</div>
                  <div>
                    <strong>Tool access and autonomy</strong>
                    <p>
                      No tools are enabled for this agent yet. Tool execution
                      and approval controls will be introduced in a later
                      milestone. The current policy requires approval.
                    </p>
                    <span>0 TOOLS ALLOWED · REQUIRE ALL APPROVALS</span>
                  </div>
                </section>

                {isArchived && (
                  <div className="agent-lab-readonly-note">
                    This agent is archived and cannot be edited or reactivated.
                  </div>
                )}

                <div className="agent-lab-form-footer">
                  <div className="agent-lab-form-footer-meta">
                    {selectedAgent
                      ? `Agent ID · ${selectedAgent.agent_id}`
                      : "New agents are saved as drafts."}
                  </div>

                  {!isArchived && (
                    <button
                      className="agent-lab-primary-button"
                      type="submit"
                      disabled={!canSave}
                    >
                      {isSaving ? "Saving…" : "Save draft"}
                      <span aria-hidden="true">→</span>
                    </button>
                  )}
                </div>
              </form>

              {selectedAgent && !isArchived && (
                <div className="agent-lab-lifecycle-actions">
                  <div>
                    <strong>Lifecycle</strong>
                    <p>
                      {selectedAgent.status === "active"
                        ? "This agent is available for future execution."
                        : "Activate this definition when it is ready to be used."}
                    </p>
                  </div>

                  <div className="agent-lab-lifecycle-buttons">
                    {selectedAgent.status === "draft" && (
                      <button
                        className="agent-lab-activate-button"
                        type="button"
                        onClick={() => void handleActivate()}
                        disabled={isBusy}
                      >
                        {isChangingStatus ? "Activating…" : "Activate agent"}
                      </button>
                    )}

                    {confirmArchive ? (
                      <>
                        <button
                          className="agent-lab-danger-button"
                          type="button"
                          onClick={() => void handleArchive()}
                          disabled={isBusy}
                        >
                          Confirm archive
                        </button>
                        <button
                          className="agent-lab-secondary-button"
                          type="button"
                          onClick={() => setConfirmArchive(false)}
                          disabled={isBusy}
                        >
                          Keep agent
                        </button>
                      </>
                    ) : (
                      <button
                        className="agent-lab-archive-button"
                        type="button"
                        onClick={() => setConfirmArchive(true)}
                        disabled={isBusy}
                      >
                        Archive
                      </button>
                    )}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="agent-lab-editor-empty">
              <div className="agent-lab-empty-symbol">◎</div>
              <span className="agent-lab-section-label">AGENT WORKSPACE</span>
              <h2>Create your first agent</h2>
              <p>
                An agent combines a purpose, instructions, a model and a
                controlled tool policy. Start with a focused role; you can
                refine it as the platform grows.
              </p>
              <button
                className="agent-lab-primary-button"
                type="button"
                onClick={startCreating}
              >
                <span aria-hidden="true">＋</span>
                Create agent
              </button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

export default AgentLaboratory;