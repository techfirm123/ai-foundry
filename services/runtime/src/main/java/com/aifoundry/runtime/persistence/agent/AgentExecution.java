package com.aifoundry.runtime.persistence.agent;

import java.time.OffsetDateTime;

public record AgentExecution(
    String executionId,
    String agentId,
    AgentExecutionState state,
    OffsetDateTime createdAt,
    OffsetDateTime updatedAt,
    OffsetDateTime startedAt,
    OffsetDateTime finishedAt,
    String error) {}
