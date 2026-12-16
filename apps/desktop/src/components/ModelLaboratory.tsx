
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";

import {
  cancelOllamaStream,
  DEFAULT_GENERATION_OPTIONS,
  getOllamaProviderStatus,
  listOllamaModels,
  streamOllamaChat,
  type ChatCompletionRequest,
  type ChatCompletionResponse,
  type ChatMessage,
  type ChatStreamEvent,
  type ModelInfo,
  type ProviderStatus,
} from "../lib/core-runtime";

import "./ModelLaboratory.css";

type ConversationMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: Date;
};

function getErrorMessage(error: unknown): string {
  if (typeof error === "string") {
    return error;
  }

  if (error instanceof Error) {
    return error.message;
  }

  return "An unexpected error occurred.";
}

function formatBytes(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes)) {
    return "Size unavailable";
  }

  if (bytes < 1024 ** 3) {
    return `${(bytes / 1024 ** 2).toFixed(0)} MB`;
  }

  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}

function formatDuration(durationNs: number | null): string {
  if (durationNs === null) {
    return "—";
  }

  return `${(durationNs / 1_000_000_000).toFixed(2)} s`;
}

function getTokensPerSecond(
  response: ChatCompletionResponse,
): string {
  if (
    response.eval_count === null ||
    response.eval_duration === null ||
    response.eval_duration <= 0
  ) {
    return "—";
  }

  const tokensPerSecond =
    response.eval_count / (response.eval_duration / 1_000_000_000);

  return `${tokensPerSecond.toFixed(1)} tok/s`;
}

function createMessageId(): string {
  return (
    globalThis.crypto?.randomUUID?.() ??
    `message-${Date.now()}-${Math.random().toString(16).slice(2)}`
  );
}

function ModelLaboratory() {
  const [providerStatus, setProviderStatus] =
    useState<ProviderStatus | null>(null);

  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [lastResponse, setLastResponse] =
    useState<ChatCompletionResponse | null>(null);

  const [prompt, setPrompt] = useState("");
  const [systemPrompt, setSystemPrompt] = useState(
    "You are a helpful assistant. Give clear, accurate and concise answers.",
  );

  const [temperature, setTemperature] = useState(
    DEFAULT_GENERATION_OPTIONS.temperature,
  );
  const [topP, setTopP] = useState(DEFAULT_GENERATION_OPTIONS.top_p);
  const [topK, setTopK] = useState(DEFAULT_GENERATION_OPTIONS.top_k);
  const [numPredict, setNumPredict] = useState(
    DEFAULT_GENERATION_OPTIONS.num_predict,
  );

  const [isRefreshing, setIsRefreshing] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [showSettings, setShowSettings] = useState(true);

  const [providerError, setProviderError] = useState<string | null>(null);
  const [catalogueError, setCatalogueError] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [streamNotice, setStreamNotice] = useState<string | null>(null);

  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);

  const activeStreamIdRef = useRef<string | null>(null);
  const streamedContentRef = useRef("");
  const isMountedRef = useRef(true);

  const [activeAssistantMessageId, setActiveAssistantMessageId] =
    useState<string | null>(null);

  const refreshProviderData = useCallback(async () => {
    setIsRefreshing(true);
    setProviderError(null);
    setCatalogueError(null);

    const [statusResult, modelsResult] = await Promise.allSettled([
      getOllamaProviderStatus(),
      listOllamaModels(),
    ]);

    if (statusResult.status === "fulfilled") {
      setProviderStatus(statusResult.value);
    } else {
      setProviderStatus(null);
      setProviderError(getErrorMessage(statusResult.reason));
    }

    if (modelsResult.status === "fulfilled") {
      const discoveredModels = modelsResult.value.models;

      setModels(discoveredModels);
      setSelectedModel((current) => {
        if (
          current &&
          discoveredModels.some((model) => model.model === current)
        ) {
          return current;
        }

        return discoveredModels[0]?.model ?? "";
      });
    } else {
      setModels([]);
      setSelectedModel("");
      setCatalogueError(getErrorMessage(modelsResult.reason));
    }

    setIsRefreshing(false);
  }, []);

  useEffect(() => {
    isMountedRef.current = true;

    void refreshProviderData();

    return () => {
      isMountedRef.current = false;

      const activeStreamId = activeStreamIdRef.current;

      if (activeStreamId) {
        void cancelOllamaStream(activeStreamId).catch(() => undefined);
      }
    };
  }, [refreshProviderData]);

  /**
   * Automatically follows new messages and streamed tokens only while
   * the user is already near the bottom of the conversation.
   *
   * Using the messages container instead of scrollIntoView prevents
   * scrolling the entire page and avoids pulling the user away from
   * the Stop button when they manually scroll upward.
   */
  useEffect(() => {
    const container = messagesContainerRef.current;

    if (!container || !shouldAutoScrollRef.current) {
      return;
    }

    container.scrollTo({
      top: container.scrollHeight,
      behavior: "auto",
    });
  }, [messages, isSending]);

  /**
   * Tracks whether the user wants to follow the newest messages.
   * Scrolling upward disables automatic following.
   * Returning within 96px of the bottom re-enables it.
   */
  const handleMessagesScroll = () => {
    const container = messagesContainerRef.current;

    if (!container) {
      return;
    }

    const distanceFromBottom =
      container.scrollHeight -
      container.scrollTop -
      container.clientHeight;

    shouldAutoScrollRef.current = distanceFromBottom <= 96;
  };

  const selectedModelInfo = models.find(
    (model) => model.model === selectedModel,
  );

  const providerConnected = providerStatus?.status === "connected";

  const discardEmptyAssistantMessage = (messageId: string) => {
    setMessages((current) =>
      current.filter(
        (message) =>
          message.id !== messageId || message.content.trim().length > 0,
      ),
    );
  };

  const handleStreamEvent = (
    event: ChatStreamEvent,
    assistantMessageId: string,
    modelForRequest: string,
  ) => {
    if (!isMountedRef.current) {
      return;
    }

    switch (event.event) {
      case "token": {
        const token = event.content ?? "";

        if (token.length === 0) {
          return;
        }

        streamedContentRef.current += token;

        setMessages((current) =>
          current.map((message) =>
            message.id === assistantMessageId
              ? {
                  ...message,
                  content: message.content + token,
                }
              : message,
          ),
        );

        break;
      }

      case "completed": {
        const completedResponse: ChatCompletionResponse = {
          model: event.model ?? modelForRequest,
          created_at: new Date().toISOString(),
          message: {
            role: "assistant",
            content: streamedContentRef.current,
          },
          done: true,
          done_reason: event.done_reason ?? null,
          total_duration: event.total_duration ?? null,
          load_duration: event.load_duration ?? null,
          prompt_eval_count: event.prompt_eval_count ?? null,
          prompt_eval_duration: event.prompt_eval_duration ?? null,
          eval_count: event.eval_count ?? null,
          eval_duration: event.eval_duration ?? null,
        };

        setLastResponse(completedResponse);
        setStreamNotice(null);
        break;
      }

      case "error": {
        setRequestError(
          event.error ?? "The streaming inference request failed.",
        );

        discardEmptyAssistantMessage(assistantMessageId);
        break;
      }

      case "cancelled": {
        discardEmptyAssistantMessage(assistantMessageId);

        setStreamNotice(
          "Generation stopped. Any response received so far has been retained.",
        );
        break;
      }
    }
  };

  const handleSendMessage = async (
    event: FormEvent<HTMLFormElement>,
  ) => {
    event.preventDefault();

    const userPrompt = prompt.trim();

    if (!userPrompt || !selectedModel || isSending) {
      return;
    }

    const userMessage: ConversationMessage = {
      id: createMessageId(),
      role: "user",
      content: userPrompt,
      createdAt: new Date(),
    };

    const assistantMessage: ConversationMessage = {
      id: createMessageId(),
      role: "assistant",
      content: "",
      createdAt: new Date(),
    };

    const nextMessages = [...messages, userMessage];

    // A new prompt should always start at the latest conversation position.
    shouldAutoScrollRef.current = true;

    setMessages([...nextMessages, assistantMessage]);
    setPrompt("");
    setRequestError(null);
    setStreamNotice(null);
    setLastResponse(null);

    const streamId = `stream-${createMessageId()}`;

    activeStreamIdRef.current = streamId;
    streamedContentRef.current = "";

    setActiveAssistantMessageId(assistantMessage.id);
    setIsSending(true);
    setIsCancelling(false);

    const requestMessages: ChatMessage[] = [];

    if (systemPrompt.trim()) {
      requestMessages.push({
        role: "system",
        content: systemPrompt.trim(),
      });
    }

    requestMessages.push(
      ...nextMessages.map((message) => ({
        role: message.role,
        content: message.content,
      })),
    );

    const request: ChatCompletionRequest = {
      model: selectedModel,
      messages: requestMessages,
      options: {
        temperature,
        top_p: topP,
        top_k: topK,
        seed: null,
        num_predict: numPredict,
      },
    };

    try {
      await streamOllamaChat(
        streamId,
        request,
        (streamEvent) =>
          handleStreamEvent(
            streamEvent,
            assistantMessage.id,
            selectedModel,
          ),
      );
    } catch (error) {
      if (isMountedRef.current) {
        setRequestError(getErrorMessage(error));
        discardEmptyAssistantMessage(assistantMessage.id);
      }
    } finally {
      if (activeStreamIdRef.current === streamId) {
        activeStreamIdRef.current = null;
      }

      if (isMountedRef.current) {
        setIsSending(false);
        setIsCancelling(false);
        setActiveAssistantMessageId(null);
      }
    }
  };

  const handleStopGeneration = async () => {
    const streamId = activeStreamIdRef.current;

    if (!streamId || isCancelling) {
      return;
    }

    setIsCancelling(true);

    try {
      const cancellationRequested = await cancelOllamaStream(streamId);

      if (!cancellationRequested && isMountedRef.current) {
        setIsCancelling(false);
      }
    } catch (error) {
      if (isMountedRef.current) {
        setRequestError(
          `Could not stop the generation: ${getErrorMessage(error)}`,
        );
        setIsCancelling(false);
      }
    }
  };

  const handleClearConversation = () => {
    if (isSending) {
      return;
    }

    setMessages([]);
    setLastResponse(null);
    setRequestError(null);
    setStreamNotice(null);
    shouldAutoScrollRef.current = true;
  };

  return (
    <section className="model-lab">
      <header className="model-lab-heading">
        <div>
          <div className="model-lab-eyebrow">
            <span className="model-lab-eyebrow-line" />
            MODEL ENGINEERING
          </div>

          <h1>Model Laboratory</h1>

          <p>
            Discover local models, experiment with generation settings and
            understand how models respond.
          </p>
        </div>

        <button
          className="model-lab-refresh"
          type="button"
          onClick={() => void refreshProviderData()}
          disabled={isRefreshing || isSending}
        >
          <span aria-hidden="true">{isRefreshing ? "…" : "↻"}</span>
          {isRefreshing ? "Refreshing" : "Refresh models"}
        </button>
      </header>

      <section className="model-lab-provider">
        <div className="model-lab-provider-icon">◈</div>

        <div className="model-lab-provider-copy">
          <span className="model-lab-provider-label">
            INFERENCE PROVIDER
          </span>
          <strong>Ollama</strong>
          <span className="model-lab-provider-url">
            {providerStatus?.base_url ?? "http://127.0.0.1:11434"}
          </span>
        </div>

        <div
          className={`model-lab-provider-status ${
            providerConnected ? "connected" : "disconnected"
          }`}
          aria-live="polite"
        >
          <span />
          {providerStatus?.status?.toUpperCase() ??
            (isRefreshing ? "CHECKING" : "UNKNOWN")}
        </div>
      </section>

      {providerError && (
        <div className="model-lab-alert" role="alert">
          <strong>Provider status unavailable</strong>
          <span>{providerError}</span>
        </div>
      )}

      <div className="model-lab-layout">
        <section className="model-lab-chat-card">
          <div className="model-lab-chat-header">
            <div>
              <span className="model-lab-card-label">PLAYGROUND</span>
              <h2>Inference workspace</h2>
            </div>

            <button
              className="model-lab-text-button"
              type="button"
              onClick={handleClearConversation}
              disabled={messages.length === 0 || isSending}
            >
              Clear conversation
            </button>
          </div>

          <div className="model-lab-model-select">
            <label htmlFor="model-selection">ACTIVE MODEL</label>

            <select
              id="model-selection"
              value={selectedModel}
              onChange={(event) => {
                setSelectedModel(event.currentTarget.value);
                setLastResponse(null);
              }}
              disabled={isRefreshing || models.length === 0 || isSending}
            >
              {models.length === 0 && (
                <option value="">
                  {isRefreshing ? "Discovering models…" : "No models found"}
                </option>
              )}

              {models.map((model) => (
                <option key={model.model} value={model.model}>
                  {model.name}
                </option>
              ))}
            </select>

            {selectedModelInfo && (
              <span className="model-lab-model-hint">
                {selectedModelInfo.details?.parameter_size ?? "Model"} ·{" "}
                {formatBytes(selectedModelInfo.size)}
              </span>
            )}
          </div>

          {catalogueError && (
            <div className="model-lab-inline-error" role="alert">
              Could not load the model catalogue: {catalogueError}
            </div>
          )}

          <div
            className="model-lab-messages"
            aria-live="polite"
            ref={messagesContainerRef}
            onScroll={handleMessagesScroll}
          >
            {messages.length === 0 && !isSending && (
              <div className="model-lab-empty-state">
                <div className="model-lab-empty-symbol">✳</div>
                <h3>Start exploring your model</h3>

                <p>
                  Select an installed model, enter a prompt and send your
                  first inference request.
                </p>

                {models.length === 0 && !isRefreshing && (
                  <span className="model-lab-empty-note">
                    Install a model with Ollama, then refresh the catalogue.
                  </span>
                )}
              </div>
            )}

            {messages.map((message) => {
              const isActiveAssistant =
                message.role === "assistant" &&
                message.id === activeAssistantMessageId &&
                isSending;

              return (
                <article
                  className={`model-lab-message ${message.role}`}
                  key={message.id}
                >
                  <div className="model-lab-message-avatar">
                    {message.role === "user" ? "YOU" : "AI"}
                  </div>

                  <div className="model-lab-message-content">
                    <div className="model-lab-message-meta">
                      <strong>
                        {message.role === "user" ? "You" : "Assistant"}
                      </strong>
                      <time>
                        {message.createdAt.toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </time>
                    </div>

                    <p>
                      {message.content}
                      {isActiveAssistant && (
                        <span
                          className="model-lab-stream-cursor"
                          aria-hidden="true"
                        >
                          ▍
                        </span>
                      )}
                    </p>
                  </div>
                </article>
              );
            })}

            {isSending && (
              <div className="model-lab-generating" role="status">
                <span className="model-lab-loading-dot" />
                <span className="model-lab-loading-dot" />
                <span className="model-lab-loading-dot" />
                <span>
                  {isCancelling
                    ? "Stopping generation…"
                    : "Streaming response…"}
                </span>
              </div>
            )}
          </div>

          {requestError && (
            <div
              className="model-lab-alert model-lab-request-error"
              role="alert"
            >
              <strong>Inference request failed</strong>
              <span>{requestError}</span>
            </div>
          )}

          {streamNotice && (
            <div className="model-lab-muted" role="status">
              {streamNotice}
            </div>
          )}

          <form className="model-lab-composer" onSubmit={handleSendMessage}>
            <label htmlFor="model-prompt">YOUR PROMPT</label>

            <textarea
              id="model-prompt"
              value={prompt}
              onChange={(event) => setPrompt(event.currentTarget.value)}
              placeholder="Ask your model something…"
              rows={3}
              disabled={isSending || !selectedModel}
            />

            <div className="model-lab-composer-footer">
              <span>
                {selectedModel
                  ? `Using ${selectedModelInfo?.name ?? selectedModel}`
                  : "Select a model to begin"}
              </span>

              {isSending ? (
                <button
                  className="model-lab-send-button model-lab-stop-button"
                  type="button"
                  onClick={() => void handleStopGeneration()}
                  disabled={isCancelling}
                >
                  {isCancelling ? "Stopping…" : "Stop generation"}
                  <span aria-hidden="true">■</span>
                </button>
              ) : (
                <button
                  className="model-lab-send-button"
                  type="submit"
                  disabled={
                    !selectedModel || !prompt.trim() || isRefreshing
                  }
                >
                  Run inference
                  <span aria-hidden="true">↗</span>
                </button>
              )}
            </div>
          </form>
        </section>

        <aside className="model-lab-controls">
          <section className="model-lab-control-card">
            <button
              className="model-lab-control-heading"
              type="button"
              onClick={() => setShowSettings((current) => !current)}
              aria-expanded={showSettings}
            >
              <span>
                <span className="model-lab-card-label">CONFIGURATION</span>
                <strong>Generation settings</strong>
              </span>

              <span className="model-lab-chevron">
                {showSettings ? "−" : "+"}
              </span>
            </button>

            {showSettings && (
              <div className="model-lab-settings">
                <label htmlFor="system-prompt">SYSTEM INSTRUCTIONS</label>

                <textarea
                  id="system-prompt"
                  className="model-lab-system-prompt"
                  rows={4}
                  value={systemPrompt}
                  onChange={(event) =>
                    setSystemPrompt(event.currentTarget.value)
                  }
                  disabled={isSending}
                />

                <div className="model-lab-setting">
                  <div>
                    <label htmlFor="temperature">Temperature</label>
                    <output>{temperature.toFixed(1)}</output>
                  </div>

                  <input
                    id="temperature"
                    type="range"
                    min="0"
                    max="2"
                    step="0.1"
                    value={temperature}
                    onChange={(event) =>
                      setTemperature(Number(event.currentTarget.value))
                    }
                    disabled={isSending}
                  />

                  <p>Controls response variability.</p>
                </div>

                <div className="model-lab-setting">
                  <div>
                    <label htmlFor="top-p">Top P</label>
                    <output>{topP.toFixed(2)}</output>
                  </div>

                  <input
                    id="top-p"
                    type="range"
                    min="0.01"
                    max="1"
                    step="0.01"
                    value={topP}
                    onChange={(event) =>
                      setTopP(Number(event.currentTarget.value))
                    }
                    disabled={isSending}
                  />

                  <p>Controls the nucleus sampling threshold.</p>
                </div>

                <div className="model-lab-setting">
                  <div>
                    <label htmlFor="top-k">Top K</label>
                    <output>{topK}</output>
                  </div>

                  <input
                    id="top-k"
                    type="range"
                    min="0"
                    max="100"
                    step="1"
                    value={topK}
                    onChange={(event) =>
                      setTopK(Number(event.currentTarget.value))
                    }
                    disabled={isSending}
                  />

                  <p>Limits the candidate token pool.</p>
                </div>

                <div className="model-lab-setting">
                  <div>
                    <label htmlFor="num-predict">Maximum output tokens</label>
                    <output>{numPredict}</output>
                  </div>

                  <input
                    id="num-predict"
                    type="range"
                    min="1"
                    max="4096"
                    step="1"
                    value={numPredict}
                    onChange={(event) =>
                      setNumPredict(Number(event.currentTarget.value))
                    }
                    disabled={isSending}
                  />

                  <p>Sets the maximum generated token count.</p>
                </div>
              </div>
            )}
          </section>

          <section className="model-lab-control-card model-lab-model-card">
            <span className="model-lab-card-label">MODEL INFORMATION</span>

            {selectedModelInfo ? (
              <>
                <h3>{selectedModelInfo.name}</h3>

                <dl>
                  <div>
                    <dt>Family</dt>
                    <dd>{selectedModelInfo.details?.family ?? "—"}</dd>
                  </div>
                  <div>
                    <dt>Parameters</dt>
                    <dd>
                      {selectedModelInfo.details?.parameter_size ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt>Quantization</dt>
                    <dd>
                      {selectedModelInfo.details?.quantization_level ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt>Disk size</dt>
                    <dd>{formatBytes(selectedModelInfo.size)}</dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="model-lab-muted">
                Select an installed model to inspect its metadata.
              </p>
            )}
          </section>

          <section className="model-lab-control-card model-lab-metrics-card">
            <span className="model-lab-card-label">LATEST INFERENCE</span>

            {lastResponse ? (
              <dl>
                <div>
                  <dt>Prompt tokens</dt>
                  <dd>{lastResponse.prompt_eval_count ?? "—"}</dd>
                </div>
                <div>
                  <dt>Generated tokens</dt>
                  <dd>{lastResponse.eval_count ?? "—"}</dd>
                </div>
                <div>
                  <dt>Generation speed</dt>
                  <dd>{getTokensPerSecond(lastResponse)}</dd>
                </div>
                <div>
                  <dt>Total duration</dt>
                  <dd>{formatDuration(lastResponse.total_duration)}</dd>
                </div>
              </dl>
            ) : (
              <p className="model-lab-muted">
                Metrics will appear after your first completed inference.
              </p>
            )}
          </section>
        </aside>
      </div>
    </section>
  );
}

export default ModelLaboratory;
