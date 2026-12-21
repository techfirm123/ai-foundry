package com.aifoundry.runtime.provider;

public record ChatMessage(String role, String content) {

  public ChatMessage {
    if (role == null
        || !(role.equals("system") || role.equals("user") || role.equals("assistant"))) {
      throw new IllegalArgumentException("Message role must be system, user or assistant.");
    }

    if (content == null || content.isEmpty() || content.length() > 100_000) {
      throw new IllegalArgumentException(
          "Message content must contain between 1 and 100000 characters.");
    }
  }
}
