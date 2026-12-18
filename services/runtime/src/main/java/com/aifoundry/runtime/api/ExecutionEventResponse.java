package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecutionEvent;
import java.time.OffsetDateTime;
import java.util.Locale;

public record ExecutionEventResponse(
    String executionId,
    int sequence,
    String event,
    String state,
    String content,
    String toolId,
    String toolCallId,
    String approvalId,
    String error,
    OffsetDateTime occurredAt) {

  public static ExecutionEventResponse from(AgentExecutionEvent event) {
    return new ExecutionEventResponse(
        event.executionId(),
        event.sequence(),
        event.event().name().toLowerCase(Locale.ROOT),
        event.state() == null ? null : event.state().name().toLowerCase(Locale.ROOT),
        event.content(),
        event.toolId(),
        event.toolCallId(),
        event.approvalId(),
        event.error(),
        event.occurredAt());
  }
}
