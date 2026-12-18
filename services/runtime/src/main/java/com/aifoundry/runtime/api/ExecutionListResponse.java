package com.aifoundry.runtime.api;

import java.util.List;

public record ExecutionListResponse(List<ExecutionResponse> items, int limit, int offset) {}
