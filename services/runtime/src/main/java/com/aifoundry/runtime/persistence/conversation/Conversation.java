package com.aifoundry.runtime.persistence.conversation;

import java.time.OffsetDateTime;
import tools.jackson.databind.JsonNode;

public record Conversation(
    String conversationId,
    String title,
    String model,
    JsonNode generationOptions,
    OffsetDateTime createdAt,
    OffsetDateTime updatedAt) {}
