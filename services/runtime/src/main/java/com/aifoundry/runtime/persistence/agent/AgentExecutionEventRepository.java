package com.aifoundry.runtime.persistence.agent;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

@Repository
public class AgentExecutionEventRepository {

  private final JdbcTemplate jdbcTemplate;

  public AgentExecutionEventRepository(JdbcTemplate jdbcTemplate) {
    this.jdbcTemplate = jdbcTemplate;
  }

  public List<AgentExecutionEvent> findByExecutionId(
      String executionId, int afterSequence, int limit) {

    if (afterSequence < 0) {
      throw new IllegalArgumentException("afterSequence cannot be negative.");
    }

    if (limit < 1 || limit > 1000) {
      throw new IllegalArgumentException("limit must be between 1 and 1000.");
    }

    if (!executionExists(executionId)) {
      throw new ExecutionNotFoundException(executionId);
    }

    return jdbcTemplate.query(
        """
        SELECT
            execution_id,
            sequence,
            event,
            state,
            content,
            tool_id,
            tool_call_id,
            approval_id,
            error,
            occurred_at
        FROM agent_execution_events
        WHERE execution_id = ?
          AND sequence > ?
        ORDER BY sequence ASC
        LIMIT ?
        """,
        rowMapper(),
        executionId,
        afterSequence,
        limit);
  }

  private boolean executionExists(String executionId) {
    try {
      Integer count =
          jdbcTemplate.queryForObject(
              """
              SELECT COUNT(*)
              FROM agent_executions
              WHERE execution_id = ?
              """,
              Integer.class,
              executionId);

      return count != null && count > 0;
    } catch (EmptyResultDataAccessException exception) {
      return false;
    }
  }

  private RowMapper<AgentExecutionEvent> rowMapper() {
    return this::mapEvent;
  }

  private AgentExecutionEvent mapEvent(ResultSet resultSet, int rowNumber) throws SQLException {

    try {
      String state = resultSet.getString("state");

      return new AgentExecutionEvent(
          resultSet.getString("execution_id"),
          resultSet.getInt("sequence"),
          AgentEventType.fromDatabase(resultSet.getString("event")),
          state == null ? null : AgentExecutionState.fromDatabase(state),
          resultSet.getString("content"),
          resultSet.getString("tool_id"),
          resultSet.getString("tool_call_id"),
          resultSet.getString("approval_id"),
          resultSet.getString("error"),
          PersistenceValues.timestamp(resultSet, "occurred_at"));
    } catch (RuntimeException exception) {
      throw new IllegalStateException(
          "A persisted agent execution event is invalid or corrupted.", exception);
    }
  }

  public static class ExecutionNotFoundException extends RuntimeException {

    public ExecutionNotFoundException(String executionId) {
      super("Execution '" + executionId + "' was not found.");
    }
  }
}
