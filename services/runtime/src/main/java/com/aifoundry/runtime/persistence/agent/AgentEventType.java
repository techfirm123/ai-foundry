package com.aifoundry.runtime.persistence.agent;

public enum AgentEventType {
  RUN_STARTED,
  STATE_CHANGED,
  MESSAGE_DELTA,
  APPROVAL_REQUIRED,
  TOOL_STARTED,
  TOOL_COMPLETED,
  RUN_COMPLETED,
  RUN_FAILED,
  RUN_CANCELLED;

  public static AgentEventType fromDatabase(String value) {
    return valueOf(value.toUpperCase());
  }
}
