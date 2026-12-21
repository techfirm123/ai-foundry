package com.aifoundry.runtime.persistence.conversation;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

@Repository
public class ConversationMessageRepository {

  private final JdbcTemplate jdbcTemplate;
  private final JsonMapper jsonMapper;
  private final TransactionTemplate transactionTemplate;

  public ConversationMessageRepository(
      JdbcTemplate jdbcTemplate,
      JsonMapper jsonMapper,
      DataSourceTransactionManager transactionManager) {

    this.jdbcTemplate = jdbcTemplate;
    this.jsonMapper = jsonMapper;
    this.transactionTemplate = new TransactionTemplate(transactionManager);
  }

  public ConversationMessage append(
      String messageId,
      String conversationId,
      ConversationMessageRole role,
      String content,
      String metadataJson) {

    ConversationRepository.validateIdentifier(messageId, "messageId", 128);
    ConversationRepository.validateIdentifier(conversationId, "conversationId", 128);

    if (role == null) {
      throw new IllegalArgumentException("Message role is required.");
    }

    if (content == null || content.isEmpty() || content.length() > 1_000_000) {
      throw new IllegalArgumentException("Message content must contain 1 to 1000000 characters.");
    }

    String metadata = metadataJson == null || metadataJson.isBlank() ? "{}" : metadataJson;

    validateJson(metadata);

    return transactionTemplate.execute(
        status -> appendWithinTransaction(messageId, conversationId, role, content, metadata));
  }

  public List<ConversationMessage> findByConversationId(
      String conversationId, int afterSequence, int limit) {

    ConversationRepository.validateIdentifier(conversationId, "conversationId", 128);

    if (afterSequence < 0) {
      throw new IllegalArgumentException("afterSequence cannot be negative.");
    }

    if (limit < 1 || limit > 1000) {
      throw new IllegalArgumentException("limit must be between 1 and 1000.");
    }

    if (!conversationExists(conversationId)) {
      throw new ConversationNotFoundException(conversationId);
    }

    return jdbcTemplate.query(
        """
        SELECT
            message_id,
            conversation_id,
            sequence,
            role,
            content,
            metadata_json,
            created_at
        FROM conversation_messages
        WHERE conversation_id = ?
          AND sequence > ?
        ORDER BY sequence ASC
        LIMIT ?
        """,
        rowMapper(),
        conversationId,
        afterSequence,
        limit);
  }

  private ConversationMessage appendWithinTransaction(
      String messageId,
      String conversationId,
      ConversationMessageRole role,
      String content,
      String metadata) {

    String now = OffsetDateTime.now(ZoneOffset.UTC).toString();

    /*
     * Acquire SQLite's write lock before calculating the next sequence.
     * The parent-row update and message insert are part of the same transaction.
     */
    int updated =
        jdbcTemplate.update(
            """
            UPDATE conversations
            SET updated_at = CASE
                WHEN updated_at > ? THEN updated_at
                ELSE ?
            END
            WHERE conversation_id = ?
            """,
            now,
            now,
            conversationId);

    if (updated == 0) {
      throw new ConversationNotFoundException(conversationId);
    }

    Integer currentSequence =
        jdbcTemplate.queryForObject(
            """
            SELECT COALESCE(MAX(sequence), 0)
            FROM conversation_messages
            WHERE conversation_id = ?
            """,
            Integer.class,
            conversationId);

    int nextSequence = (currentSequence == null ? 0 : currentSequence) + 1;

    jdbcTemplate.update(
        """
        INSERT INTO conversation_messages (
            message_id,
            conversation_id,
            sequence,
            role,
            content,
            metadata_json,
            created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        messageId,
        conversationId,
        nextSequence,
        role.toDatabase(),
        content,
        metadata,
        now);

    return findMessage(messageId);
  }

  private ConversationMessage findMessage(String messageId) {
    return jdbcTemplate.queryForObject(
        """
        SELECT
            message_id,
            conversation_id,
            sequence,
            role,
            content,
            metadata_json,
            created_at
        FROM conversation_messages
        WHERE message_id = ?
        """,
        rowMapper(),
        messageId);
  }

  private boolean conversationExists(String conversationId) {
    Integer count =
        jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM conversations WHERE conversation_id = ?",
            Integer.class,
            conversationId);

    return count != null && count > 0;
  }

  private RowMapper<ConversationMessage> rowMapper() {
    return this::mapMessage;
  }

  private ConversationMessage mapMessage(ResultSet resultSet, int rowNumber) throws SQLException {

    try {
      return new ConversationMessage(
          resultSet.getString("message_id"),
          resultSet.getString("conversation_id"),
          resultSet.getInt("sequence"),
          ConversationMessageRole.fromDatabase(resultSet.getString("role")),
          resultSet.getString("content"),
          jsonMapper.readTree(resultSet.getString("metadata_json")),
          OffsetDateTime.parse(resultSet.getString("created_at")));
    } catch (RuntimeException exception) {
      throw new IllegalStateException(
          "A persisted conversation message is invalid or corrupted.", exception);
    }
  }

  private void validateJson(String value) {
    try {
      jsonMapper.readTree(value);
    } catch (RuntimeException exception) {
      throw new IllegalArgumentException("metadataJson must contain valid JSON.", exception);
    }
  }
}
