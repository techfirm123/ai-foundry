package com.aifoundry.runtime.api;

import java.util.List;

public record ExecutionEventListResponse(
    String executionId, int afterSequence, List<ExecutionEventResponse> items, int limit) {}
