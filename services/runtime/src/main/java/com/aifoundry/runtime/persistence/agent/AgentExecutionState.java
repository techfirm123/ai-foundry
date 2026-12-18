package com.aifoundry.runtime.persistence.agent;

public enum AgentExecutionState {
  QUEUED,
  PREPARING,
  RUNNING,
  AWAITING_APPROVAL,
  COMPLETED,
  FAILED,
  CANCELLED;

  public static AgentExecutionState fromDatabase(String value) {
    return valueOf(value.toUpperCase());
  }
}
