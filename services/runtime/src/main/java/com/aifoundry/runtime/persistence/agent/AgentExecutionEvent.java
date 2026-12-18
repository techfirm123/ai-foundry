package com.aifoundry.runtime.persistence.agent;

import java.time.OffsetDateTime;

public record AgentExecutionEvent(
    String executionId,
    int sequence,
    AgentEventType event,
    AgentExecutionState state,
    String content,
    String toolId,
    String toolCallId,
    String approvalId,
    String error,
    OffsetDateTime occurredAt) {}
