package com.aifoundry.runtime.persistence.agent;

import java.time.OffsetDateTime;
import tools.jackson.databind.JsonNode;

public record AgentDefinition(
    String agentId,
    String name,
    String description,
    String instructions,
    JsonNode model,
    JsonNode toolPolicy,
    AgentDefinitionStatus status,
    int version,
    OffsetDateTime createdAt,
    OffsetDateTime updatedAt) {}
