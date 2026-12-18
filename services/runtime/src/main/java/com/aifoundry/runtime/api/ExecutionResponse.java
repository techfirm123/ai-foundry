package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecution;
import java.time.OffsetDateTime;
import java.util.Locale;

public record ExecutionResponse(
    String executionId,
    String agentId,
    String state,
    OffsetDateTime createdAt,
    OffsetDateTime updatedAt,
    OffsetDateTime startedAt,
    OffsetDateTime finishedAt,
    String error) {

  public static ExecutionResponse from(AgentExecution execution) {
    return new ExecutionResponse(
        execution.executionId(),
        execution.agentId(),
        execution.state().name().toLowerCase(Locale.ROOT),
        execution.createdAt(),
        execution.updatedAt(),
        execution.startedAt(),
        execution.finishedAt(),
        execution.error());
  }
}
