package com.aifoundry.runtime.persistence.agent;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

@Repository
public class AgentExecutionRepository {

  private static final String SELECT_COLUMNS =
      """
      SELECT
          execution_id,
          agent_id,
          state,
          created_at,
          updated_at,
          started_at,
          finished_at,
          error
      FROM agent_executions
      """;

  private final JdbcTemplate jdbcTemplate;

  public AgentExecutionRepository(JdbcTemplate jdbcTemplate) {
    this.jdbcTemplate = jdbcTemplate;
  }

  public Optional<AgentExecution> findById(String executionId) {
    List<AgentExecution> results =
        jdbcTemplate.query(SELECT_COLUMNS + " WHERE execution_id = ?", rowMapper(), executionId);

    return results.stream().findFirst();
  }

  public List<AgentExecution> findAll(
      String agentId, AgentExecutionState state, int limit, int offset) {

    validatePagination(limit, offset);

    List<String> conditions = new ArrayList<>();
    List<Object> parameters = new ArrayList<>();

    if (agentId != null) {
      conditions.add("agent_id = ?");
      parameters.add(agentId);
    }

    if (state != null) {
      conditions.add("state = ?");
      parameters.add(state.name().toLowerCase());
    }

    String whereClause = conditions.isEmpty() ? "" : " WHERE " + String.join(" AND ", conditions);

    parameters.add(limit);
    parameters.add(offset);

    String sql =
        SELECT_COLUMNS
            + whereClause
            + """
            ORDER BY created_at DESC, execution_id ASC
            LIMIT ? OFFSET ?
            """;

    return jdbcTemplate.query(sql, rowMapper(), parameters.toArray());
  }

  private RowMapper<AgentExecution> rowMapper() {
    return this::mapExecution;
  }

  private AgentExecution mapExecution(ResultSet resultSet, int rowNumber) throws SQLException {

    try {
      return new AgentExecution(
          resultSet.getString("execution_id"),
          resultSet.getString("agent_id"),
          AgentExecutionState.fromDatabase(resultSet.getString("state")),
          PersistenceValues.timestamp(resultSet, "created_at"),
          PersistenceValues.timestamp(resultSet, "updated_at"),
          PersistenceValues.timestamp(resultSet, "started_at"),
          PersistenceValues.timestamp(resultSet, "finished_at"),
          resultSet.getString("error"));
    } catch (RuntimeException exception) {
      throw new IllegalStateException(
          "A persisted agent execution is invalid or corrupted.", exception);
    }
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
