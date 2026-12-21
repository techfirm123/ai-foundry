export interface HealthResponse {
  status: "UP" | "DOWN";
  service: string;
  version: string;
  timestamp: string;
}

export interface ProviderStatus {
  providerId: string;
  displayName: string;
  status: "connected" | "disconnected" | string;
  baseUrl: string;
  version: string | null;
  message: string;
}

export interface ModelDetails {
  format: string | null;
  family: string | null;
  parameterSize: string | null;
  quantizationLevel: string | null;
}

export interface ModelInfo {
  name: string;
  model: string;
  size: number | null;
  digest: string | null;
  modifiedAt: string | null;
  details: ModelDetails | null;
}

export interface ModelListResponse {
  providerId: string;
  models: ModelInfo[];
}

export interface GenerationOptions {
  temperature: number;
  topP: number;
  topK: number;
  seed: number | null;
  numPredict: number;
}

export interface ChatMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

export interface StreamChatRequest {
  model: string;
  messages: ChatMessage[];
  options: GenerationOptions;
}

export type StreamEvent =
  | { type: "start"; model: string }
  | { type: "token"; content: string }
  | {
      type: "completed";
      model: string;
      doneReason: string | null;
      totalDuration: number | null;
      loadDuration: number | null;
      promptEvalCount: number | null;
      promptEvalDuration: number | null;
      evalCount: number | null;
      evalDuration: number | null;
    }
  | { type: "error"; code: string; message: string };

interface SessionResponse {
  authenticated: boolean;
  csrfToken: string;
  expiresInSeconds: number;
}

export class ApiError extends Error {
  readonly status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const SESSION_ENDPOINT = "/api/v1/session";
const HEALTH_ENDPOINT = "/api/v1/health";
const PROVIDERS_ENDPOINT = "/api/v1/providers";
const OLLAMA_HEALTH_ENDPOINT = `${PROVIDERS_ENDPOINT}/ollama/health`;
const OLLAMA_MODELS_ENDPOINT = `${PROVIDERS_ENDPOINT}/ollama/models`;
const OLLAMA_STREAM_ENDPOINT = `${PROVIDERS_ENDPOINT}/ollama/chat/stream`;
const REQUEST_TIMEOUT_MS = 5_000;

let csrfToken: string | null = null;
let sessionInitialization: Promise<void> | null = null;

async function fetchWithTimeout(
  input: RequestInfo | URL,
  init: RequestInit = {},
): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    return await fetch(input, {
      ...init,
      signal: controller.signal,
    });
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError("The runtime request timed out.");
    }

    throw new ApiError("Unable to connect to the AI Foundry runtime.");
  } finally {
    window.clearTimeout(timeoutId);
  }
}

async function readJson<T>(response: Response): Promise<T> {
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError("The runtime returned an invalid response.", response.status);
  }
}

async function createResponseError(response: Response, fallbackMessage: string): Promise<ApiError> {
  let message = fallbackMessage;

  try {
    const body = (await response.json()) as { message?: string };

    if (body.message) {
      message = body.message;
    }
  } catch {
    // Keep the fallback message when the response is not JSON.
  }

  return new ApiError(message, response.status);
}

async function establishSession(): Promise<void> {
  const existingSession = await fetchWithTimeout(SESSION_ENDPOINT, {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  });

  if (existingSession.ok) {
    const session = await readJson<SessionResponse>(existingSession);

    if (!session.authenticated || !session.csrfToken) {
      throw new ApiError("The runtime returned an invalid session.");
    }

    csrfToken = session.csrfToken;
    return;
  }

  if (existingSession.status !== 401) {
    throw await createResponseError(
      existingSession,
      "Unable to restore the local runtime session.",
    );
  }

  const bootstrapResponse = await fetchWithTimeout(SESSION_ENDPOINT, {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  });

  if (!bootstrapResponse.ok) {
    throw await createResponseError(
      bootstrapResponse,
      "Unable to establish a local runtime session.",
    );
  }

  const session = await readJson<SessionResponse>(bootstrapResponse);

  if (!session.authenticated || !session.csrfToken) {
    throw new ApiError("The runtime did not establish an authenticated session.");
  }

  csrfToken = session.csrfToken;
}

async function ensureSession(): Promise<void> {
  if (!sessionInitialization) {
    sessionInitialization = establishSession().catch((error: unknown) => {
      sessionInitialization = null;
      csrfToken = null;
      throw error;
    });
  }

  await sessionInitialization;
}

export async function apiFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
): Promise<Response> {
  await ensureSession();

  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);

  headers.set("Accept", "application/json");

  const safeMethods = new Set(["GET", "HEAD", "OPTIONS"]);

  if (!safeMethods.has(method)) {
    if (!csrfToken) {
      throw new ApiError("The CSRF token is not available. Refresh the application session.");
    }

    headers.set("X-CSRF-TOKEN", csrfToken);
  }

  const response = await fetchWithTimeout(input, {
    ...init,
    method,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });

  if (response.status === 401) {
    csrfToken = null;
    sessionInitialization = null;
  }

  return response;
}

export async function getHealth(): Promise<HealthResponse> {
  const response = await apiFetch(HEALTH_ENDPOINT);

  if (!response.ok) {
    throw await createResponseError(response, "The AI Foundry runtime is unavailable.");
  }

  return readJson<HealthResponse>(response);
}

export async function getOllamaHealth(): Promise<ProviderStatus> {
  const response = await apiFetch(OLLAMA_HEALTH_ENDPOINT);

  if (!response.ok) {
    throw await createResponseError(response, "Unable to check Ollama availability.");
  }

  return readJson<ProviderStatus>(response);
}

export async function getOllamaModels(): Promise<ModelListResponse> {
  const response = await apiFetch(OLLAMA_MODELS_ENDPOINT);

  if (!response.ok) {
    throw await createResponseError(response, "Unable to retrieve Ollama models.");
  }

  return readJson<ModelListResponse>(response);
}

/**
 * Streams NDJSON events from the runtime.
 *
 * This deliberately does not use fetchWithTimeout: model generation can
 * legitimately take much longer than the five-second API request timeout.
 */
export async function streamChat(
  request: StreamChatRequest,
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  await ensureSession();

  if (!csrfToken) {
    throw new ApiError("The CSRF token is not available. Refresh the application session.");
  }

  let response: Response;

  try {
    response = await fetch(OLLAMA_STREAM_ENDPOINT, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/x-ndjson",
        "Content-Type": "application/json",
        "X-CSRF-TOKEN": csrfToken,
      },
      body: JSON.stringify(request),
    });
  } catch (error: unknown) {
    if (signal.aborted) {
      return;
    }

    throw new ApiError(
      error instanceof Error ? error.message : "Unable to start the streaming request.",
    );
  }

  if (!response.ok) {
    throw await createResponseError(response, "The model request could not be started.");
  }

  if (!response.body) {
    throw new ApiError("The runtime did not provide a streaming response.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  function processLine(line: string): void {
    const trimmed = line.trim();

    if (!trimmed) {
      return;
    }

    try {
      onEvent(JSON.parse(trimmed) as StreamEvent);
    } catch (error: unknown) {
      if (error instanceof SyntaxError) {
        throw new ApiError("The runtime returned an invalid streaming event.");
      }

      throw error;
    }
  }

  try {
    while (!signal.aborted) {
      const { value, done } = await reader.read();

      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });

      let newlineIndex = buffer.indexOf("\n");

      while (newlineIndex !== -1) {
        processLine(buffer.slice(0, newlineIndex));
        buffer = buffer.slice(newlineIndex + 1);
        newlineIndex = buffer.indexOf("\n");
      }
    }

    buffer += decoder.decode();

    if (!signal.aborted && buffer.trim()) {
      processLine(buffer);
    }
  } catch (error: unknown) {
    if (!signal.aborted) {
      throw error;
    }
  } finally {
    if (signal.aborted) {
      await reader.cancel().catch(() => undefined);
    }

    reader.releaseLock();
  }
}

export async function endSession(): Promise<void> {
  const response = await apiFetch(SESSION_ENDPOINT, {
    method: "DELETE",
  });

  if (!response.ok) {
    throw await createResponseError(response, "Unable to end the runtime session.");
  }

  csrfToken = null;
  sessionInitialization = null;
}
