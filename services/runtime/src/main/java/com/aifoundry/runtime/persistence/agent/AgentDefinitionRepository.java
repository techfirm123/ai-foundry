package com.aifoundry.runtime.persistence.agent;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

@Repository
public class AgentDefinitionRepository {

  private static final String SELECT_COLUMNS =
      """
      SELECT
          agent_id,
          name,
          description,
          instructions,
          model_json,
          tool_policy_json,
          status,
          version,
          created_at,
          updated_at
      FROM agent_definitions
      """;

  private final JdbcTemplate jdbcTemplate;
  private final JsonMapper objectMapper;

  public AgentDefinitionRepository(JdbcTemplate jdbcTemplate, JsonMapper objectMapper) {
    this.jdbcTemplate = jdbcTemplate;
    this.objectMapper = objectMapper;
  }

  public Optional<AgentDefinition> findById(String agentId) {
    List<AgentDefinition> results =
        jdbcTemplate.query(SELECT_COLUMNS + " WHERE agent_id = ?", rowMapper(), agentId);

    return results.stream().findFirst();
  }

  public List<AgentDefinition> findAll(AgentDefinitionStatus status, int limit, int offset) {

    validatePagination(limit, offset);

    if (status == null) {
      return jdbcTemplate.query(
          SELECT_COLUMNS
              + """
              ORDER BY updated_at DESC, agent_id ASC
              LIMIT ? OFFSET ?
              """,
          rowMapper(),
          limit,
          offset);
    }

    return jdbcTemplate.query(
        SELECT_COLUMNS
            + """
            WHERE status = ?
            ORDER BY updated_at DESC, agent_id ASC
            LIMIT ? OFFSET ?
            """,
        rowMapper(),
        status.name().toLowerCase(),
        limit,
        offset);
  }

  private RowMapper<AgentDefinition> rowMapper() {
    return this::mapDefinition;
  }

  private AgentDefinition mapDefinition(ResultSet resultSet, int rowNumber) throws SQLException {

    return new AgentDefinition(
        resultSet.getString("agent_id"),
        resultSet.getString("name"),
        resultSet.getString("description"),
        resultSet.getString("instructions"),
        PersistenceValues.json(objectMapper, resultSet, "model_json"),
        PersistenceValues.json(objectMapper, resultSet, "tool_policy_json"),
        AgentDefinitionStatus.fromDatabase(resultSet.getString("status")),
        resultSet.getInt("version"),
        PersistenceValues.timestamp(resultSet, "created_at"),
        PersistenceValues.timestamp(resultSet, "updated_at"));
  }

  private static void validatePagination(int limit, int offset) {
    if (limit < 1 || limit > 200) {
      throw new IllegalArgumentException("limit must be between 1 and 200.");
    }

    if (offset < 0) {
      throw new IllegalArgumentException("offset cannot be negative.");
    }
  }
}
