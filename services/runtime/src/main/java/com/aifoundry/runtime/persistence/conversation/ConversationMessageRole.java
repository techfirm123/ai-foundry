package com.aifoundry.runtime.persistence.conversation;

public enum ConversationMessageRole {
  SYSTEM,
  USER,
  ASSISTANT;

  public static ConversationMessageRole fromDatabase(String value) {
    return valueOf(value.toUpperCase());
  }

  public String toDatabase() {
    return name().toLowerCase();
  }
}
