package com.aifoundry.runtime.api;

import java.util.List;

public record AgentListResponse(List<AgentDefinitionResponse> items, int limit, int offset) {}
