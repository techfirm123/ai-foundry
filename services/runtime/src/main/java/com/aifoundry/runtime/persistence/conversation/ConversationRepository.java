package com.aifoundry.runtime.persistence.conversation;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

@Repository
public class ConversationRepository {

  private static final String SELECT_COLUMNS =
      """
      SELECT
          conversation_id,
          title,
          model,
          generation_options_json,
          created_at,
          updated_at
      FROM conversations
      """;

  private final JdbcTemplate jdbcTemplate;
  private final JsonMapper jsonMapper;

  public ConversationRepository(JdbcTemplate jdbcTemplate, JsonMapper jsonMapper) {
    this.jdbcTemplate = jdbcTemplate;
    this.jsonMapper = jsonMapper;
  }

  public Conversation create(
      String conversationId, String title, String model, String generationOptionsJson) {

    validateIdentifier(conversationId, "conversationId", 128);
    validateTitle(title);
    validateModel(model);

    String options =
        generationOptionsJson == null || generationOptionsJson.isBlank()
            ? "{}"
            : generationOptionsJson;

    validateJson(options, "generationOptionsJson");

    String now = OffsetDateTime.now(ZoneOffset.UTC).toString();

    jdbcTemplate.update(
        """
        INSERT INTO conversations (
            conversation_id,
            title,
            model,
            generation_options_json,
            created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        conversationId,
        title.trim(),
        model.trim(),
        options,
        now,
        now);

    return findById(conversationId).orElseThrow();
  }

  public Optional<Conversation> findById(String conversationId) {
    validateIdentifier(conversationId, "conversationId", 128);

    List<Conversation> results =
        jdbcTemplate.query(
            SELECT_COLUMNS + " WHERE conversation_id = ?", rowMapper(), conversationId);

    return results.stream().findFirst();
  }

  public List<Conversation> findAll(int limit, int offset) {
    validatePagination(limit, offset);

    return jdbcTemplate.query(
        SELECT_COLUMNS
            + """
            ORDER BY updated_at DESC, conversation_id ASC
            LIMIT ? OFFSET ?
            """,
        rowMapper(),
        limit,
        offset);
  }

  public Conversation rename(String conversationId, String title) {
    validateIdentifier(conversationId, "conversationId", 128);
    validateTitle(title);

    String now = OffsetDateTime.now(ZoneOffset.UTC).toString();

    int updated =
        jdbcTemplate.update(
            """
            UPDATE conversations
            SET
                title = ?,
                updated_at = CASE
                    WHEN updated_at > ? THEN updated_at
                    ELSE ?
                END
            WHERE conversation_id = ?
            """,
            title.trim(),
            now,
            now,
            conversationId);

    if (updated == 0) {
      throw new ConversationNotFoundException(conversationId);
    }

    return findById(conversationId).orElseThrow();
  }

  public boolean delete(String conversationId) {
    validateIdentifier(conversationId, "conversationId", 128);

    return jdbcTemplate.update(
            "DELETE FROM conversations WHERE conversation_id = ?", conversationId)
        > 0;
  }

  private RowMapper<Conversation> rowMapper() {
    return this::mapConversation;
  }

  private Conversation mapConversation(ResultSet resultSet, int rowNumber) throws SQLException {

    try {
      return new Conversation(
          resultSet.getString("conversation_id"),
          resultSet.getString("title"),
          resultSet.getString("model"),
          jsonMapper.readTree(resultSet.getString("generation_options_json")),
          OffsetDateTime.parse(resultSet.getString("created_at")),
          OffsetDateTime.parse(resultSet.getString("updated_at")));
    } catch (RuntimeException exception) {
      throw new IllegalStateException(
          "A persisted conversation is invalid or corrupted.", exception);
    }
  }

  static void validateIdentifier(String value, String field, int maxLength) {
    if (value == null || value.isBlank() || value.length() > maxLength) {
      throw new IllegalArgumentException(
          field + " must contain between 1 and " + maxLength + " characters.");
    }
  }

  static void validateTitle(String title) {
    if (title == null || title.isBlank() || title.trim().length() > 200) {
      throw new IllegalArgumentException("Conversation title must contain 1 to 200 characters.");
    }
  }

  static void validateModel(String model) {
    if (model == null || model.isBlank() || model.trim().length() > 256) {
      throw new IllegalArgumentException("Model must contain 1 to 256 characters.");
    }
  }

  static void validatePagination(int limit, int offset) {
    if (limit < 1 || limit > 200) {
      throw new IllegalArgumentException("limit must be between 1 and 200.");
    }

    if (offset < 0) {
      throw new IllegalArgumentException("offset cannot be negative.");
    }
  }

  private void validateJson(String value, String field) {
    try {
      jsonMapper.readTree(value);
    } catch (RuntimeException exception) {
      throw new IllegalArgumentException(field + " must contain valid JSON.", exception);
    }
  }
}
