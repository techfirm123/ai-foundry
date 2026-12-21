package com.aifoundry.runtime.provider;

public record ChatCompletionResponse(
    String model,
    String createdAt,
    ChatResponseMessage message,
    boolean done,
    String doneReason,
    Long totalDuration,
    Long loadDuration,
    Long promptEvalCount,
    Long promptEvalDuration,
    Long evalCount,
    Long evalDuration) {}
