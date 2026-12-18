export interface HealthResponse {
  status: "UP" | "DOWN";
  service: string;
  version: string;
  timestamp: string;
}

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
    const body = (await response.json()) as {
      message?: string;
    };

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
    headers: {
      Accept: "application/json",
    },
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
    headers: {
      Accept: "application/json",
    },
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
  const response = await apiFetch(HEALTH_ENDPOINT, {
    method: "GET",
  });

  if (!response.ok) {
    throw await createResponseError(response, "The AI Foundry runtime is unavailable.");
  }

  return readJson<HealthResponse>(response);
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
