package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentDefinition;
import java.time.OffsetDateTime;
import tools.jackson.databind.JsonNode;

public record AgentDefinitionResponse(
    String agentId,
    String name,
    String description,
    String instructions,
    JsonNode model,
    JsonNode toolPolicy,
    String status,
    int version,
    OffsetDateTime createdAt,
    OffsetDateTime updatedAt) {

  public static AgentDefinitionResponse from(AgentDefinition definition) {
    return new AgentDefinitionResponse(
        definition.agentId(),
        definition.name(),
        definition.description(),
        definition.instructions(),
        definition.model(),
        definition.toolPolicy(),
        definition.status().name().toLowerCase(java.util.Locale.ROOT),
        definition.version(),
        definition.createdAt(),
        definition.updatedAt());
  }
}
