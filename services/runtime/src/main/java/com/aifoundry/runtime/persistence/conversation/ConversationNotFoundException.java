package com.aifoundry.runtime.persistence.conversation;

public class ConversationNotFoundException extends RuntimeException {

  public ConversationNotFoundException(String conversationId) {
    super("Conversation '" + conversationId + "' was not found.");
  }
}
