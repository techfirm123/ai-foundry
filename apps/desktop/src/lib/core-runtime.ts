import { Channel, invoke } from "@tauri-apps/api/core";

export type CoreRuntimeState = "running" | "stopped" | "degraded";

export interface CoreRuntimeStatus {
  state: CoreRuntimeState;
  processRunning: boolean;
  apiHealthy: boolean;
  message: string;
}

export interface ProviderStatus {
  provider_id: string;
  display_name: string;
  status: "connected" | "disconnected";
  base_url: string;
  version: string | null;
  message: string;
}

export interface ModelDetails {
  format: string | null;
  family: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
}

export interface ModelInfo {
  name: string;
  model: string;
  size: number | null;
  digest: string | null;
  modified_at: string | null;
  details: ModelDetails | null;
}

export interface ModelListResponse {
  provider_id: string;
  models: ModelInfo[];
}

export type ChatRole = "system" | "user" | "assistant";

export interface ChatMessage {
  role: ChatRole;
  content: string;
}

export interface GenerationOptions {
  temperature: number;
  top_p: number;
  top_k: number;
  seed: number | null;
  num_predict: number;
}

export interface ChatCompletionRequest {
  model: string;
  messages: ChatMessage[];
  options: GenerationOptions;
}

export interface ChatCompletionResponse {
  model: string;
  created_at: string;
  message: ChatMessage;
  done: boolean;
  done_reason: string | null;
  total_duration: number | null;
  load_duration: number | null;
  prompt_eval_count: number | null;
  prompt_eval_duration: number | null;
  eval_count: number | null;
  eval_duration: number | null;
}

export type ChatStreamEventType =
  | "token"
  | "completed"
  | "error"
  | "cancelled";

export interface ChatStreamEvent {
  event: ChatStreamEventType;
  content?: string;
  model?: string;
  done_reason?: string;
  total_duration?: number;
  load_duration?: number;
  prompt_eval_count?: number;
  prompt_eval_duration?: number;
  eval_count?: number;
  eval_duration?: number;
  error?: string;
}

export type ChatStreamEventHandler = (event: ChatStreamEvent) => void;

export const DEFAULT_GENERATION_OPTIONS: GenerationOptions = {
  temperature: 0.7,
  top_p: 0.9,
  top_k: 40,
  seed: null,
  num_predict: 512,
};

export function getCoreRuntimeStatus(): Promise<CoreRuntimeStatus> {
  return invoke<CoreRuntimeStatus>("get_core_status");
}

export function getOllamaProviderStatus(): Promise<ProviderStatus> {
  return invoke<ProviderStatus>("get_ollama_provider_status");
}

export function listOllamaModels(): Promise<ModelListResponse> {
  return invoke<ModelListResponse>("list_ollama_models_command");
}

/**
 * Performs non-streaming inference.
 *
 * Retained for callers that need a single completed response.
 */
export function chatWithOllama(
  request: ChatCompletionRequest,
): Promise<ChatCompletionResponse> {
  return invoke<ChatCompletionResponse>("chat_with_ollama_command", {
    request,
  });
}

/**
 * Starts streaming inference through a Tauri IPC channel.
 *
 * The Rust command returns as soon as the streaming task is scheduled.
 * This promise deliberately remains pending until a terminal stream event
 * arrives, or until the command invocation itself fails.
 */
export function streamOllamaChat(
  streamId: string,
  request: ChatCompletionRequest,
  onEvent: ChatStreamEventHandler,
): Promise<void> {
  const channel = new Channel<ChatStreamEvent>();

  return new Promise<void>((resolve, reject) => {
    let settled = false;

    const finish = (error?: unknown) => {
      if (settled) {
        return;
      }

      settled = true;
      channel.onmessage = () => undefined;

      if (error !== undefined) {
        reject(error);
      } else {
        resolve();
      }
    };

    channel.onmessage = (event) => {
      try {
        onEvent(event);
      } catch (error) {
        finish(error);
        return;
      }

      if (
        event.event === "completed" ||
        event.event === "error" ||
        event.event === "cancelled"
      ) {
        finish();
      }
    };

    void invoke<void>("stream_ollama_chat_command", {
      streamId,
      request,
      onEvent: channel,
    }).catch(finish);
  });
}

/**
 * Requests cancellation of one active inference stream.
 *
 * Returns false when the stream has already finished or is unknown.
 */
export function cancelOllamaStream(streamId: string): Promise<boolean> {
  return invoke<boolean>("cancel_ollama_stream_command", {
    streamId,
  });
}