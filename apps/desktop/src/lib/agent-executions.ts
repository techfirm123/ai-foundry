import { Channel, invoke } from "@tauri-apps/api/core";

export type AgentExecutionState =
  | "queued"
  | "preparing"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed"
  | "cancelled";

export type AgentExecutionEventType =
  | "run_started"
  | "state_changed"
  | "message_delta"
  | "approval_required"
  | "tool_started"
  | "tool_completed"
  | "run_completed"
  | "run_failed"
  | "run_cancelled";

export interface AgentExecution {
  execution_id: string;
  agent_id: string;
  state: AgentExecutionState;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
}

export interface AgentExecutionEvent {
  execution_id: string;
  sequence: number;
  event: AgentExecutionEventType;
  state?: AgentExecutionState | null;
  content?: string | null;
  tool_id?: string | null;
  tool_call_id?: string | null;
  approval_id?: string | null;
  error?: string | null;
  occurred_at: string;
}

export type AgentExecutionStreamMessage =
  | { kind: "event"; event: AgentExecutionEvent }
  | { kind: "error"; message: string }
  | { kind: "cancelled" };

export interface StartAgentExecutionOptions {
  /** A unique client-side identifier used only to manage this stream. */
  streamId: string;
  agentId: string;
  message: string;
  conversationId?: string;
  onMessage: (message: AgentExecutionStreamMessage) => void;
}

/** Creates a unique identifier for one desktop-to-Core execution stream. */
export function createAgentExecutionStreamId(): string {
  return crypto.randomUUID();
}

/**
 * Starts an agent execution. The command resolves once the stream is
 * registered; execution events and asynchronous errors arrive on onMessage.
 */
export function streamAgentExecution(
  options: StartAgentExecutionOptions,
): Promise<void> {
  const channel = new Channel<AgentExecutionStreamMessage>();
  channel.onmessage = options.onMessage;

  return invoke<void>("stream_agent_execution_command", {
    streamId: options.streamId,
    agentId: options.agentId,
    message: options.message,
    conversationId: options.conversationId ?? null,
    onEvent: channel,
  });
}

/** Requests cancellation by closing the Core streaming connection. */
export function cancelAgentExecutionStream(streamId: string): Promise<boolean> {
  return invoke<boolean>("cancel_agent_execution_stream_command", { streamId });
}

/** Retrieves the latest durable execution record from Core. */
export function getAgentExecution(executionId: string): Promise<AgentExecution> {
  return invoke<AgentExecution>("get_agent_execution_command", { executionId });
}

/** Replays durable execution events after the supplied sequence cursor. */
export function listAgentExecutionEvents(
  executionId: string,
  afterSequence = 0,
  limit = 100,
): Promise<AgentExecutionEvent[]> {
  return invoke<AgentExecutionEvent[]>("list_agent_execution_events_command", {
    executionId,
    afterSequence,
    limit,
  });
}