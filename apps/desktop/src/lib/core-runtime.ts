import { invoke } from "@tauri-apps/api/core";

export type CoreRuntimeState = "running" | "stopped" | "degraded";

export interface CoreRuntimeStatus {
  state: CoreRuntimeState;
  processRunning: boolean;
  apiHealthy: boolean;
  message: string;
}

export function getCoreRuntimeStatus(): Promise<CoreRuntimeStatus> {
  return invoke<CoreRuntimeStatus>("get_core_status");
}