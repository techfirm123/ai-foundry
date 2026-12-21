package com.aifoundry.runtime.persistence.conversation;

import java.time.OffsetDateTime;
import tools.jackson.databind.JsonNode;

public record ConversationMessage(
    String messageId,
    String conversationId,
    int sequence,
    ConversationMessageRole role,
    String content,
    JsonNode metadata,
    OffsetDateTime createdAt) {}
