package com.aifoundry.runtime.persistence.conversation;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.aifoundry.runtime.persistence.agent.FoundrySchemaV3TestFixture;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.SingleConnectionDataSource;
import tools.jackson.databind.json.JsonMapper;

class ConversationPersistenceRepositoryTest {

  @TempDir Path temporaryDirectory;

  private SingleConnectionDataSource dataSource;
  private JdbcTemplate jdbcTemplate;
  private ConversationRepository conversationRepository;
  private ConversationMessageRepository messageRepository;

  @BeforeEach
  void setUp() {
    dataSource =
        new SingleConnectionDataSource(
            "jdbc:sqlite:" + temporaryDirectory.resolve("foundry-test.sqlite3"), true);

    jdbcTemplate = new JdbcTemplate(dataSource);
    jdbcTemplate.execute("PRAGMA foreign_keys = ON");

    FoundrySchemaV3TestFixture.create(jdbcTemplate);
    createConversationSchema();

    JsonMapper jsonMapper = JsonMapper.builder().build();

    conversationRepository = new ConversationRepository(jdbcTemplate, jsonMapper);
    messageRepository =
        new ConversationMessageRepository(
            jdbcTemplate, jsonMapper, new DataSourceTransactionManager(dataSource));
  }

  @AfterEach
  void tearDown() {
    dataSource.destroy();
  }

  @Test
  void createsAndRetrievesConversation() {
    Conversation created =
        conversationRepository.create(
            "conversation-alpha",
            "Research session",
            "gemma4:12b",
            "{\"temperature\":0.7,\"numPredict\":512}");

    Conversation retrieved = conversationRepository.findById("conversation-alpha").orElseThrow();

    assertEquals(created.conversationId(), retrieved.conversationId());
    assertEquals("Research session", retrieved.title());
    assertEquals("gemma4:12b", retrieved.model());
    assertEquals(0.7, retrieved.generationOptions().get("temperature").asDouble());
    assertEquals(512, retrieved.generationOptions().get("numPredict").asInt());
    assertEquals(created.createdAt(), retrieved.createdAt());
  }

  @Test
  void usesEmptyObjectForMissingGenerationOptions() {
    Conversation conversation =
        conversationRepository.create("conversation-alpha", "Research session", "gemma4:12b", null);

    assertTrue(conversation.generationOptions().isObject());
    assertTrue(conversation.generationOptions().isEmpty());
  }

  @Test
  void returnsEmptyWhenConversationDoesNotExist() {
    assertTrue(conversationRepository.findById("missing").isEmpty());
  }

  @Test
  void renamesConversationAndUpdatesTimestamp() {
    Conversation created =
        conversationRepository.create("conversation-alpha", "Original title", "gemma4:12b", null);

    Conversation renamed = conversationRepository.rename("conversation-alpha", "Updated title");

    assertEquals("Updated title", renamed.title());
    assertFalse(renamed.updatedAt().isBefore(created.updatedAt()));
    assertEquals(created.createdAt(), renamed.createdAt());
  }

  @Test
  void returnsConversationsInUpdatedOrderWithPagination() {
    conversationRepository.create("conversation-alpha", "First", "gemma4:12b", null);
    conversationRepository.create("conversation-beta", "Second", "qwen3.5:9b", null);

    conversationRepository.rename("conversation-alpha", "First updated");

    List<Conversation> firstPage = conversationRepository.findAll(1, 0);
    List<Conversation> secondPage = conversationRepository.findAll(1, 1);

    assertEquals(1, firstPage.size());
    assertEquals("conversation-alpha", firstPage.getFirst().conversationId());
    assertEquals(1, secondPage.size());
    assertEquals("conversation-beta", secondPage.getFirst().conversationId());
  }

  @Test
  void appendsMessagesWithIncreasingSequenceNumbers() {
    createConversation();

    ConversationMessage first =
        messageRepository.append(
            "message-one",
            "conversation-alpha",
            ConversationMessageRole.USER,
            "Hello Foundry",
            null);

    ConversationMessage second =
        messageRepository.append(
            "message-two",
            "conversation-alpha",
            ConversationMessageRole.ASSISTANT,
            "Hello. How can I help?",
            "{\"doneReason\":\"stop\"}");

    assertEquals(1, first.sequence());
    assertEquals(2, second.sequence());
    assertEquals(ConversationMessageRole.USER, first.role());
    assertEquals(ConversationMessageRole.ASSISTANT, second.role());
    assertTrue(first.metadata().isObject());
    assertEquals("stop", second.metadata().get("doneReason").asString());
  }

  @Test
  void retrievesMessagesInSequenceOrderWithPagination() {
    createConversation();
    appendMessage("message-one", "First message");
    appendMessage("message-two", "Second message");
    appendMessage("message-three", "Third message");

    List<ConversationMessage> firstPage =
        messageRepository.findByConversationId("conversation-alpha", 0, 2);

    List<ConversationMessage> secondPage =
        messageRepository.findByConversationId("conversation-alpha", 2, 2);

    assertEquals(2, firstPage.size());
    assertEquals(1, firstPage.get(0).sequence());
    assertEquals(2, firstPage.get(1).sequence());

    assertEquals(1, secondPage.size());
    assertEquals(3, secondPage.getFirst().sequence());
    assertEquals("Third message", secondPage.getFirst().content());
  }

  @Test
  void updatesConversationTimestampWhenAppendingMessage() {
    Conversation created = createConversation();

    messageRepository.append(
        "message-one", "conversation-alpha", ConversationMessageRole.USER, "Hello", null);

    Conversation updated = conversationRepository.findById("conversation-alpha").orElseThrow();

    assertFalse(updated.updatedAt().isBefore(created.updatedAt()));
  }

  @Test
  void rejectsMessagesForUnknownConversation() {
    assertThrows(
        ConversationNotFoundException.class,
        () ->
            messageRepository.append(
                "message-one",
                "missing-conversation",
                ConversationMessageRole.USER,
                "Hello",
                null));
  }

  @Test
  void rollsBackParentUpdateWhenMessageInsertFails() {
    conversationRepository.create("conversation-1", "Original title", "gemma4:12b", "{}");

    messageRepository.append(
        "message-1", "conversation-1", ConversationMessageRole.USER, "First message", "{}");

    // Capture the timestamp after the successful append.
    OffsetDateTime originalUpdatedAt =
        conversationRepository.findById("conversation-1").orElseThrow().updatedAt();

    DataAccessException exception =
        assertThrows(
            DataAccessException.class,
            () ->
                messageRepository.append(
                    "message-1",
                    "conversation-1",
                    ConversationMessageRole.ASSISTANT,
                    "Duplicate message ID",
                    "{}"));

    assertTrue(exception.getMostSpecificCause().getMessage().contains("UNIQUE constraint failed"));

    Conversation retrieved = conversationRepository.findById("conversation-1").orElseThrow();

    assertEquals(originalUpdatedAt, retrieved.updatedAt());

    List<ConversationMessage> messages =
        messageRepository.findByConversationId("conversation-1", 0, 10);

    assertEquals(1, messages.size());
    assertEquals("First message", messages.getFirst().content());
  }

  @Test
  void deletingConversationAlsoDeletesItsMessages() {
    createConversation();
    appendMessage("message-one", "Hello");
    appendMessage("message-two", "Goodbye");

    assertTrue(conversationRepository.delete("conversation-alpha"));
    assertEquals(0, countMessages());
    assertTrue(conversationRepository.findById("conversation-alpha").isEmpty());
    assertFalse(conversationRepository.delete("conversation-alpha"));
  }

  @Test
  void validatesConversationAndMessageInputs() {
    assertThrows(
        IllegalArgumentException.class,
        () -> conversationRepository.create(" ", "Title", "gemma4:12b", null));

    assertThrows(
        IllegalArgumentException.class,
        () -> conversationRepository.create("conversation-alpha", " ", "gemma4:12b", null));

    assertThrows(
        IllegalArgumentException.class,
        () ->
            conversationRepository.create("conversation-alpha", "Title", "gemma4:12b", "{invalid"));

    assertThrows(
        IllegalArgumentException.class,
        () ->
            messageRepository.append(
                "message-one", "conversation-alpha", ConversationMessageRole.USER, "", null));

    assertThrows(
        IllegalArgumentException.class,
        () -> messageRepository.findByConversationId("conversation-alpha", -1, 10));

    assertThrows(IllegalArgumentException.class, () -> conversationRepository.findAll(0, 0));
  }

  private Conversation createConversation() {
    return conversationRepository.create(
        "conversation-alpha", "Research session", "gemma4:12b", null);
  }

  private void appendMessage(String messageId, String content) {
    messageRepository.append(
        messageId, "conversation-alpha", ConversationMessageRole.USER, content, null);
  }

  private int countMessages() {
    return jdbcTemplate.queryForObject("SELECT COUNT(*) FROM conversation_messages", Integer.class);
  }

  private void createConversationSchema() {
    jdbcTemplate.execute(
        """
        CREATE TABLE conversations (
            conversation_id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL
                CHECK (length(trim(title)) > 0 AND length(title) <= 200),
            model TEXT NOT NULL
                CHECK (length(trim(model)) > 0 AND length(model) <= 256),
            generation_options_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (updated_at >= created_at)
        )
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_conversations_updated
        ON conversations(updated_at DESC, conversation_id DESC)
        """);

    jdbcTemplate.execute(
        """
        CREATE TABLE conversation_messages (
            message_id TEXT PRIMARY KEY NOT NULL,
            conversation_id TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence >= 1),
            role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
            content TEXT NOT NULL CHECK (length(content) <= 1000000),
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id)
                REFERENCES conversations(conversation_id)
                ON DELETE CASCADE,
            UNIQUE (conversation_id, sequence)
        )
        """);

    jdbcTemplate.execute(
        """
        CREATE INDEX idx_conversation_messages_sequence
        ON conversation_messages(conversation_id, sequence)
        """);

    jdbcTemplate.execute("PRAGMA user_version = 4");
  }
}
