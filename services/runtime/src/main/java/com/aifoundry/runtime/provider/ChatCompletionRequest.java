package com.aifoundry.runtime.provider;

import java.util.List;

public record ChatCompletionRequest(
    String model, List<ChatMessage> messages, GenerationOptions options) {

  public ChatCompletionRequest {
    if (model == null || model.isBlank() || model.length() > 256) {
      throw new IllegalArgumentException("Model name must contain between 1 and 256 characters.");
    }

    if (messages == null || messages.isEmpty() || messages.size() > 1000) {
      throw new IllegalArgumentException("Messages must contain between 1 and 1000 entries.");
    }

    messages = List.copyOf(messages);
    options = options == null ? GenerationOptions.defaults() : options;
  }
}
