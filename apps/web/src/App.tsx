import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  getOllamaHealth,
  getOllamaModels,
  streamChat,
  type ChatMessage,
  type GenerationOptions,
  type ModelInfo,
  type ProviderStatus,
  type StreamEvent,
} from "./lib/api";

const MarkdownMessage = lazy(() => import("./components/MarkdownMessage"));

type RuntimeState = "checking" | "connected" | "disconnected";

interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
}

interface CompletionMetrics {
  evalCount: number | null;
  evalDuration: number | null;
  totalDuration: number | null;
  loadDuration: number | null;
  promptEvalCount: number | null;
  doneReason: string | null;
}

const DEFAULT_OPTIONS: GenerationOptions = {
  temperature: 0.7,
  topP: 0.9,
  topK: 40,
  seed: null,
  numPredict: 512,
};

function createId(): string {
  return crypto.randomUUID();
}

function formatBytes(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes)) {
    return "Unknown size";
  }

  if (bytes >= 1_000_000_000) {
    return `${(bytes / 1_000_000_000).toFixed(1)} GB`;
  }

  return `${(bytes / 1_000_000).toFixed(0)} MB`;
}

function formatDuration(nanoseconds: number | null): string {
  if (nanoseconds === null || !Number.isFinite(nanoseconds)) {
    return "—";
  }

  return `${(nanoseconds / 1_000_000_000).toFixed(2)}s`;
}

function formatTokensPerSecond(metrics: CompletionMetrics | null): string {
  if (
    !metrics ||
    metrics.evalCount === null ||
    metrics.evalDuration === null ||
    metrics.evalDuration <= 0
  ) {
    return "—";
  }

  const tokensPerSecond = metrics.evalCount / (metrics.evalDuration / 1_000_000_000);

  return `${tokensPerSecond.toFixed(1)} tok/s`;
}

function formatCompletionReason(reason: string | null): string {
  switch (reason) {
    case "stop":
      return "Completed";
    case "length":
      return "Token limit reached";
    case "cancelled":
      return "Stopped";
    default:
      return reason ? `Finished · ${reason}` : "Finished";
  }
}

function App() {
  const [runtimeState, setRuntimeState] = useState<RuntimeState>("checking");
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [loadingModels, setLoadingModels] = useState(true);
  const [modelError, setModelError] = useState<string | null>(null);

  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [prompt, setPrompt] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [metrics, setMetrics] = useState<CompletionMetrics | null>(null);
  const [options, setOptions] = useState<GenerationOptions>(DEFAULT_OPTIONS);
  const [showSettings, setShowSettings] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const promptRef = useRef<HTMLTextAreaElement | null>(null);

  const refreshProvider = useCallback(async () => {
    setRuntimeState("checking");
    setLoadingModels(true);
    setModelError(null);

    try {
      const health = await getOllamaHealth();
      setProvider(health);

      if (health.status !== "connected") {
        setRuntimeState("disconnected");
        setModels([]);
        setSelectedModel("");
        setModelError(health.message || "Ollama is not available.");
        return;
      }

      setRuntimeState("connected");

      const catalogue = await getOllamaModels();
      setModels(catalogue.models);

      setSelectedModel((current) => {
        if (current && catalogue.models.some((model) => model.name === current)) {
          return current;
        }

        return catalogue.models[0]?.name ?? "";
      });

      if (catalogue.models.length === 0) {
        setModelError("Ollama is connected, but no models are installed.");
      }
    } catch (error: unknown) {
      setRuntimeState("disconnected");
      setModels([]);
      setSelectedModel("");
      setModelError(
        error instanceof ApiError
          ? error.message
          : "Unable to connect to the local model provider.",
      );
    } finally {
      setLoadingModels(false);
    }
  }, []);

  useEffect(() => {
    void refreshProvider();

    return () => {
      abortControllerRef.current?.abort();
    };
  }, [refreshProvider]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  const handleStreamEvent = useCallback((assistantId: string, event: StreamEvent) => {
    switch (event.type) {
      case "start":
        break;

      case "token":
        setMessages((current) =>
          current.map((message) =>
            message.id === assistantId
              ? { ...message, content: message.content + event.content }
              : message,
          ),
        );
        break;

      case "completed":
        setMetrics({
          evalCount: event.evalCount,
          evalDuration: event.evalDuration,
          totalDuration: event.totalDuration,
          loadDuration: event.loadDuration,
          promptEvalCount: event.promptEvalCount,
          doneReason: event.doneReason,
        });
        break;

      case "error":
        setGenerationError(event.message);
        break;
    }
  }, []);

  const sendMessage = useCallback(async () => {
    const content = prompt.trim();

    if (!content || !selectedModel || isGenerating || runtimeState !== "connected") {
      return;
    }

    setPrompt("");
    setGenerationError(null);
    setMetrics(null);
    setIsGenerating(true);

    const userMessage: ConversationMessage = {
      id: createId(),
      role: "user",
      content,
    };

    const assistantMessage: ConversationMessage = {
      id: createId(),
      role: "assistant",
      content: "",
    };

    const nextMessages = [...messages, userMessage];

    setMessages([...nextMessages, assistantMessage]);

    const apiMessages: ChatMessage[] = nextMessages.map((message) => ({
      role: message.role,
      content: message.content,
    }));

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await streamChat(
        {
          model: selectedModel,
          messages: apiMessages,
          options,
        },
        controller.signal,
        (event) => handleStreamEvent(assistantMessage.id, event),
      );

      if (!controller.signal.aborted) {
        setMessages((current) => {
          const assistant = current.find((message) => message.id === assistantMessage.id);

          if (assistant && !assistant.content) {
            return current.map((message) =>
              message.id === assistantMessage.id
                ? { ...message, content: "The model returned an empty response." }
                : message,
            );
          }

          return current;
        });
      }
    } catch (error: unknown) {
      if (!controller.signal.aborted) {
        setGenerationError(error instanceof ApiError ? error.message : "The model request failed.");
      }
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }

      setIsGenerating(false);
      promptRef.current?.focus();
    }
  }, [prompt, selectedModel, isGenerating, runtimeState, messages, options, handleStreamEvent]);

  const stopGeneration = useCallback(() => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsGenerating(false);
  }, []);

  const clearConversation = useCallback(() => {
    if (isGenerating) {
      stopGeneration();
    }

    setMessages([]);
    setGenerationError(null);
    setMetrics(null);
  }, [isGenerating, stopGeneration]);

  const updateOption = <K extends keyof GenerationOptions>(key: K, value: GenerationOptions[K]) => {
    setOptions((current) => ({ ...current, [key]: value }));
  };

  const selectedModelInfo = models.find((model) => model.name === selectedModel);

  const canSend =
    prompt.trim().length > 0 &&
    Boolean(selectedModel) &&
    !isGenerating &&
    runtimeState === "connected";

  return (
    <main className="foundry-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-symbol">F</div>
          <div>
            <div className="brand-name">AI FOUNDRY</div>
            <div className="brand-caption">PERSONAL AI ENGINEERING</div>
          </div>
        </div>

        <div className="sidebar-section-label">WORKSPACE</div>

        <button className="nav-item nav-item-active" type="button">
          <span className="nav-icon">◈</span>
          Model Laboratory
          <span className="nav-active-mark" />
        </button>

        <button className="nav-item nav-item-muted" type="button" disabled>
          <span className="nav-icon">⌘</span>
          Agent Studio
          <span className="nav-coming">SOON</span>
        </button>

        <button className="nav-item nav-item-muted" type="button" disabled>
          <span className="nav-icon">◇</span>
          Tool Registry
          <span className="nav-coming">SOON</span>
        </button>

        <button className="nav-item nav-item-muted" type="button" disabled>
          <span className="nav-icon">▤</span>
          Knowledge
          <span className="nav-coming">SOON</span>
        </button>

        <div className="sidebar-bottom">
          <div className="sidebar-runtime">
            <span
              className={`connection-dot ${
                runtimeState === "connected"
                  ? "dot-connected"
                  : runtimeState === "disconnected"
                    ? "dot-disconnected"
                    : "dot-checking"
              }`}
            />
            <div>
              <div className="sidebar-runtime-title">LOCAL RUNTIME</div>
              <div className="sidebar-runtime-subtitle">
                {runtimeState === "connected"
                  ? "Operational"
                  : runtimeState === "checking"
                    ? "Checking connection"
                    : "Unavailable"}
              </div>
            </div>
          </div>
          <div className="sidebar-version">AI FOUNDRY · 0.1.0</div>
        </div>
      </aside>

      <section className="main-area">
        <header className="workspace-header">
          <div className="breadcrumb">
            <span>WORKSPACE</span>
            <span className="breadcrumb-separator">/</span>
            <strong>MODEL LABORATORY</strong>
          </div>

          <div className="header-actions">
            <div className="local-badge">
              <span className="local-badge-dot" />
              LOCAL-FIRST
            </div>
            <button
              className="icon-button"
              type="button"
              onClick={() => void refreshProvider()}
              title="Refresh provider connection"
              aria-label="Refresh provider connection"
              disabled={loadingModels}
            >
              ↻
            </button>
          </div>
        </header>

        <div className="workspace-content">
          <section className="lab-heading">
            <div>
              <div className="section-eyebrow">EXPERIMENT · INTERACT · UNDERSTAND</div>
              <h1>Model Laboratory</h1>
              <p>
                Explore local models, experiment with generation parameters, and observe
                intelligence in action.
              </p>
            </div>

            <div className="provider-card">
              <div className="provider-card-top">
                <div className="provider-icon">O</div>
                <div>
                  <div className="provider-name">Ollama</div>
                  <div className="provider-type">LOCAL MODEL PROVIDER</div>
                </div>
                <span
                  className={`provider-status ${
                    runtimeState === "connected"
                      ? "provider-online"
                      : runtimeState === "checking"
                        ? "provider-checking"
                        : "provider-offline"
                  }`}
                >
                  {runtimeState === "connected"
                    ? "CONNECTED"
                    : runtimeState === "checking"
                      ? "CHECKING"
                      : "OFFLINE"}
                </span>
              </div>
              <div className="provider-card-bottom">
                <span>{provider?.version ? `Version ${provider.version}` : "Provider status"}</span>
                <span>{provider?.baseUrl ?? "127.0.0.1:11434"}</span>
              </div>
            </div>
          </section>

          <section className="laboratory-layout">
            <div className="chat-panel">
              <div className="chat-toolbar">
                <div className="model-selection">
                  <label htmlFor="model-select">ACTIVE MODEL</label>
                  <select
                    id="model-select"
                    value={selectedModel}
                    onChange={(event) => setSelectedModel(event.target.value)}
                    disabled={loadingModels || models.length === 0 || isGenerating}
                  >
                    {models.length === 0 && <option value="">No models available</option>}
                    {models.map((model) => (
                      <option value={model.name} key={model.name}>
                        {model.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="chat-toolbar-actions">
                  <span className="model-count">
                    {models.length} {models.length === 1 ? "MODEL" : "MODELS"}
                  </span>
                  <button
                    className={`toolbar-button ${showSettings ? "toolbar-button-active" : ""}`}
                    type="button"
                    onClick={() => setShowSettings((current) => !current)}
                  >
                    <span>☷</span> Parameters
                  </button>
                  <button
                    className="toolbar-button"
                    type="button"
                    onClick={clearConversation}
                    disabled={messages.length === 0}
                  >
                    <span>＋</span> New chat
                  </button>
                </div>
              </div>

              {modelError && (
                <div className="provider-alert" role="status">
                  <span>ⓘ</span>
                  <div>
                    <strong>
                      {runtimeState === "connected" ? "Model catalogue" : "Provider connection"}
                    </strong>
                    <p>{modelError}</p>
                  </div>
                  <button type="button" onClick={() => void refreshProvider()}>
                    Retry
                  </button>
                </div>
              )}

              <div className="conversation-area">
                {messages.length === 0 ? (
                  <div className="empty-state">
                    <div className="empty-orbit">
                      <div className="orbit orbit-one" />
                      <div className="orbit orbit-two" />
                      <div className="orbit-core">✳</div>
                    </div>
                    <div className="empty-eyebrow">YOUR EXPERIMENTATION SPACE</div>
                    <h2>Start exploring intelligence.</h2>
                    <p>
                      Ask a question, test an idea, or explore what your local model can do. Your
                      conversation stays on this machine.
                    </p>
                    <div className="suggestion-list">
                      {[
                        "Explain how transformer models work.",
                        "Help me design a resilient Java service.",
                        "What makes an AI agent different from a chatbot?",
                      ].map((suggestion) => (
                        <button
                          type="button"
                          className="suggestion-chip"
                          key={suggestion}
                          onClick={() => setPrompt(suggestion)}
                          disabled={!selectedModel || isGenerating}
                        >
                          <span>↗</span>
                          {suggestion}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="message-list">
                    {messages.map((message) => (
                      <article className={`message message-${message.role}`} key={message.id}>
                        <div className="message-avatar">{message.role === "user" ? "Y" : "✳"}</div>
                        <div className="message-body">
                          <div className="message-author">
                            {message.role === "user" ? "YOU" : selectedModel || "MODEL"}
                          </div>
                          <div className="message-content">
                            {message.content ? (
                              message.role === "assistant" ? (
                                <Suspense
                                  fallback={
                                    <span className="markdown-loading">
                                      Preparing response renderer…
                                    </span>
                                  }
                                >
                                  <MarkdownMessage content={message.content} />
                                </Suspense>
                              ) : (
                                <div className="user-message-text">{message.content}</div>
                              )
                            ) : (
                              <span className="thinking-indicator">
                                <i />
                                <i />
                                <i />
                              </span>
                            )}

                            {message.role === "assistant" &&
                              isGenerating &&
                              message.id === messages[messages.length - 1]?.id &&
                              message.content.length > 0 && <span className="stream-cursor" />}
                          </div>
                        </div>
                      </article>
                    ))}
                    <div ref={messagesEndRef} />
                  </div>
                )}
              </div>

              {generationError && (
                <div className="generation-error" role="alert">
                  <span>!</span>
                  {generationError}
                  <button type="button" onClick={() => setGenerationError(null)}>
                    Dismiss
                  </button>
                </div>
              )}

              <div className="composer-area">
                <div className="composer">
                  <textarea
                    ref={promptRef}
                    value={prompt}
                    onChange={(event) => setPrompt(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        void sendMessage();
                      }
                    }}
                    placeholder={
                      selectedModel
                        ? "Message your model… (Enter to send, Shift + Enter for new line)"
                        : "Connect Ollama and select a model to begin…"
                    }
                    disabled={!selectedModel || runtimeState !== "connected"}
                    rows={2}
                  />
                  <div className="composer-footer">
                    <span className="composer-hint">
                      <span className="keyboard-key">↵</span> to send
                      <span className="composer-divider">·</span>
                      Responses generated locally
                    </span>

                    {isGenerating ? (
                      <button className="stop-button" type="button" onClick={stopGeneration}>
                        <span className="stop-square" />
                        Stop generation
                      </button>
                    ) : (
                      <button
                        className="send-button"
                        type="button"
                        onClick={() => void sendMessage()}
                        disabled={!canSend}
                      >
                        Send <span>↑</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>

            <aside className={`inspector-panel ${showSettings ? "inspector-expanded" : ""}`}>
              <div className="inspector-section">
                <div className="inspector-heading">
                  <span>MODEL OVERVIEW</span>
                  <span className="inspector-heading-icon">◈</span>
                </div>

                {selectedModelInfo ? (
                  <>
                    <h3 className="inspector-model-name">{selectedModelInfo.name}</h3>
                    <div className="model-metadata">
                      <div>
                        <span>SIZE</span>
                        <strong>{formatBytes(selectedModelInfo.size)}</strong>
                      </div>
                      <div>
                        <span>FAMILY</span>
                        <strong>{selectedModelInfo.details?.family ?? "—"}</strong>
                      </div>
                      <div>
                        <span>PARAMETERS</span>
                        <strong>{selectedModelInfo.details?.parameterSize ?? "—"}</strong>
                      </div>
                      <div>
                        <span>QUANTIZATION</span>
                        <strong>{selectedModelInfo.details?.quantizationLevel ?? "—"}</strong>
                      </div>
                    </div>
                  </>
                ) : (
                  <p className="inspector-empty">
                    {loadingModels ? "Discovering local models…" : "No model selected."}
                  </p>
                )}
              </div>

              <div className="inspector-divider" />

              <div className="inspector-section">
                <div className="inspector-heading">
                  <span>GENERATION METRICS</span>
                  <span className="live-indicator">
                    <i /> LIVE
                  </span>
                </div>

                <div className="metrics-grid">
                  <div className="metric-card metric-primary">
                    <span>OUTPUT SPEED</span>
                    <strong>{formatTokensPerSecond(metrics)}</strong>
                  </div>
                  <div className="metric-card">
                    <span>OUTPUT TOKENS</span>
                    <strong>{metrics?.evalCount ?? "—"}</strong>
                  </div>
                  <div className="metric-card">
                    <span>GENERATION TIME</span>
                    <strong>{formatDuration(metrics?.evalDuration ?? null)}</strong>
                  </div>
                  <div className="metric-card">
                    <span>MODEL LOAD</span>
                    <strong>{formatDuration(metrics?.loadDuration ?? null)}</strong>
                  </div>
                </div>

                {metrics && (
                  <div className="completion-reason">
                    <span>GENERATION STATUS</span>
                    <strong className={metrics.doneReason === "length" ? "completion-warning" : ""}>
                      {formatCompletionReason(metrics.doneReason)}
                    </strong>
                  </div>
                )}
              </div>

              {showSettings && (
                <>
                  <div className="inspector-divider" />

                  <div className="inspector-section settings-section">
                    <div className="inspector-heading">
                      <span>GENERATION PARAMETERS</span>
                      <button
                        className="reset-button"
                        type="button"
                        onClick={() => setOptions(DEFAULT_OPTIONS)}
                      >
                        RESET
                      </button>
                    </div>

                    <label className="range-control">
                      <span>
                        Temperature <strong>{options.temperature.toFixed(1)}</strong>
                      </span>
                      <input
                        type="range"
                        min="0"
                        max="2"
                        step="0.1"
                        value={options.temperature}
                        onChange={(event) =>
                          updateOption("temperature", Number(event.target.value))
                        }
                        disabled={isGenerating}
                      />
                      <small>Controls randomness in the response.</small>
                    </label>

                    <label className="range-control">
                      <span>
                        Top P <strong>{options.topP.toFixed(2)}</strong>
                      </span>
                      <input
                        type="range"
                        min="0.05"
                        max="1"
                        step="0.05"
                        value={options.topP}
                        onChange={(event) => updateOption("topP", Number(event.target.value))}
                        disabled={isGenerating}
                      />
                      <small>Controls the cumulative probability cutoff.</small>
                    </label>

                    <label className="number-control">
                      <span>Top K</span>
                      <input
                        type="number"
                        min="0"
                        max="1000"
                        value={options.topK}
                        onChange={(event) =>
                          updateOption(
                            "topK",
                            Math.min(1000, Math.max(0, Number(event.target.value))),
                          )
                        }
                        disabled={isGenerating}
                      />
                    </label>

                    <div className="number-control">
                      <span>Maximum output tokens</span>

                      <select
                        value={
                          [512, 1024, 2048, 4096].includes(options.numPredict)
                            ? String(options.numPredict)
                            : "custom"
                        }
                        onChange={(event) => {
                          if (event.target.value !== "custom") {
                            updateOption("numPredict", Number(event.target.value));
                          }
                        }}
                        disabled={isGenerating}
                      >
                        <option value="512">512 · Short</option>
                        <option value="1024">1,024 · Medium</option>
                        <option value="2048">2,048 · Long</option>
                        <option value="4096">4,096 · Extended</option>
                        <option value="custom">Custom value</option>
                      </select>

                      <input
                        type="number"
                        min="1"
                        max="32768"
                        value={options.numPredict}
                        onChange={(event) => {
                          const value = Number(event.target.value);
                          if (Number.isInteger(value) && value >= 1 && value <= 32768) {
                            updateOption("numPredict", value);
                          }
                        }}
                        disabled={isGenerating}
                      />

                      <small>Maximum number of tokens the model can generate.</small>
                    </div>

                    <label className="number-control">
                      <span>
                        Seed <small>Optional</small>
                      </span>
                      <input
                        type="number"
                        min="0"
                        placeholder="Random"
                        value={options.seed ?? ""}
                        onChange={(event) =>
                          updateOption(
                            "seed",
                            event.target.value === ""
                              ? null
                              : Math.max(0, Number(event.target.value)),
                          )
                        }
                        disabled={isGenerating}
                      />
                    </label>
                  </div>
                </>
              )}

              <div className="inspector-footer">
                <span className="privacy-icon">⌑</span>
                <div>
                  <strong>Private by design</strong>
                  <p>
                    Inference runs on your local machine. Prompts are sent only to your configured
                    provider.
                  </p>
                </div>
              </div>
            </aside>
          </section>
        </div>
      </section>
    </main>
  );
}

export default App;
