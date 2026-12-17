import { invoke } from "@tauri-apps/api/core";

import type { GenerationOptions } from "./core-runtime";

export type AgentDefinitionStatus = "draft" | "active" | "archived";

export type AgentApprovalMode =
  | "require_all"
  | "require_mutating"
  | "allow_without_approval";

export interface AgentModelConfig {
  provider_id: string;
  model: string;
  options: GenerationOptions;
}

export interface AgentToolPolicy {
  allowed_tool_ids: string[];
  approval_mode: AgentApprovalMode;
}

export interface AgentDefinition {
  agent_id: string;
  name: string;
  description: string;
  instructions: string;
  model: AgentModelConfig;
  tool_policy: AgentToolPolicy;
  status: AgentDefinitionStatus;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface AgentDefinitionPayload {
  name: string;
  description: string;
  instructions: string;
  model: AgentModelConfig;
  tool_policy: AgentToolPolicy;
}

export interface AgentDefinitionUpdatePayload extends AgentDefinitionPayload {
  expected_version: number;
}

export interface ListAgentsOptions {
  status?: AgentDefinitionStatus;
  limit?: number;
  offset?: number;
}

export function listAgents(
  options: ListAgentsOptions = {},
): Promise<AgentDefinition[]> {
  return invoke<AgentDefinition[]>("list_agents_command", {
    status: options.status ?? null,
    limit: options.limit ?? 100,
    offset: options.offset ?? 0,
  });
}

export function getAgent(agentId: string): Promise<AgentDefinition> {
  return invoke<AgentDefinition>("get_agent_command", {
    agentId,
  });
}

export function createAgent(
  request: AgentDefinitionPayload,
): Promise<AgentDefinition> {
  return invoke<AgentDefinition>("create_agent_command", {
    request,
  });
}

export function updateAgent(
  agentId: string,
  request: AgentDefinitionUpdatePayload,
): Promise<AgentDefinition> {
  return invoke<AgentDefinition>("update_agent_command", {
    agentId,
    request,
  });
}

export function activateAgent(
  agentId: string,
  expectedVersion: number,
): Promise<AgentDefinition> {
  return invoke<AgentDefinition>("activate_agent_command", {
    agentId,
    expectedVersion,
  });
}

export function archiveAgent(
  agentId: string,
  expectedVersion: number,
): Promise<AgentDefinition> {
  return invoke<AgentDefinition>("archive_agent_command", {
    agentId,
    expectedVersion,
  });
}