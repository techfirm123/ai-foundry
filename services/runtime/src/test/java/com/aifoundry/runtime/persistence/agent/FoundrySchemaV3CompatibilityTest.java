package com.aifoundry.runtime.persistence.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.zaxxer.hikari.HikariDataSource;
import java.nio.file.Path;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;

class FoundrySchemaV3CompatibilityTest {

  @TempDir Path temporaryDirectory;

  private JdbcTemplate jdbcTemplate;
  private HikariDataSource dataSource;

  @BeforeEach
  void setUp() {
    Path databaseFile = temporaryDirectory.resolve("schema-v3-test.sqlite3");

    dataSource = new HikariDataSource();
    dataSource.setPoolName("FoundrySchemaV3TestPool");
    dataSource.setJdbcUrl("jdbc:sqlite:" + databaseFile);
    dataSource.setDriverClassName("org.sqlite.JDBC");
    dataSource.setMaximumPoolSize(1);
    dataSource.setMinimumIdle(0);

    // SQLite foreign-key enforcement must be enabled on every connection.
    dataSource.setConnectionInitSql("PRAGMA foreign_keys = ON");

    jdbcTemplate = new JdbcTemplate(dataSource);
    FoundrySchemaV3TestFixture.create(jdbcTemplate);
  }

  @AfterEach
  void tearDown() {
    if (dataSource != null) {
      dataSource.close();
    }
  }

  @Test
  void createsSchemaVersionThree() {
    Integer version = jdbcTemplate.queryForObject("PRAGMA user_version", Integer.class);

    assertEquals(3, version);
  }

  @Test
  void createsAllExpectedIndexes() {
    assertEquals(2, indexCount("agent_definitions"));
    assertEquals(2, indexCount("agent_executions"));
    assertEquals(1, indexCount("agent_execution_events"));
  }

  @Test
  void createsAppendOnlyEventTriggers() {
    Integer triggerCount =
        jdbcTemplate.queryForObject(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'trigger'
              AND name IN (
                  'trg_agent_execution_events_no_update',
                  'trg_agent_execution_events_no_delete'
              )
            """,
            Integer.class);

    assertEquals(2, triggerCount);
  }

  @Test
  void rejectsBlankAgentNames() {
    assertThrows(DataAccessException.class, () -> insertDefinition("agent-invalid", "   "));
  }

  @Test
  void rejectsInvalidAgentStatus() {
    assertThrows(
        DataAccessException.class,
        () ->
            jdbcTemplate.update(
                """
                INSERT INTO agent_definitions (
                    agent_id, name, description, instructions,
                    model_json, tool_policy_json, status, version,
                    created_at, updated_at
                ) VALUES (?, ?, '', '', '{}', '{}', ?, 1, ?, ?)
                """,
                "agent-invalid",
                "Invalid",
                "unknown",
                "2026-12-17T10:00:00Z",
                "2026-12-17T10:00:00Z"));
  }

  @Test
  void rejectsExecutionWithUnknownAgent() {
    assertThrows(
        DataAccessException.class,
        () ->
            insertExecution(
                "execution-invalid",
                "missing-agent",
                "running",
                "2026-12-17T10:00:00Z",
                null,
                null));
  }

  @Test
  void rejectsFailedExecutionWithoutError() {
    insertDefinition("agent-alpha", "Research Agent");

    assertThrows(
        DataAccessException.class,
        () ->
            insertExecution(
                "execution-invalid",
                "agent-alpha",
                "failed",
                "2026-12-17T10:00:00Z",
                "2026-12-17T10:05:00Z",
                null));
  }

  @Test
  void rejectsDuplicateEventSequence() {
    insertDefinition("agent-alpha", "Research Agent");
    insertExecution(
        "execution-alpha", "agent-alpha", "running", "2026-12-17T10:00:00Z", null, null);

    insertEvent("execution-alpha", 1, "run_started", null);

    assertThrows(
        DataAccessException.class, () -> insertEvent("execution-alpha", 1, "run_started", null));
  }

  @Test
  void rejectsEventUpdates() {
    insertDefinition("agent-alpha", "Research Agent");
    insertExecution(
        "execution-alpha", "agent-alpha", "running", "2026-12-17T10:00:00Z", null, null);
    insertEvent("execution-alpha", 1, "run_started", null);

    assertThrows(
        DataAccessException.class,
        () ->
            jdbcTemplate.update(
                """
                UPDATE agent_execution_events
                SET content = 'modified'
                WHERE execution_id = ?
                """,
                "execution-alpha"));
  }

  @Test
  void rejectsEventDeletes() {
    insertDefinition("agent-alpha", "Research Agent");
    insertExecution(
        "execution-alpha", "agent-alpha", "running", "2026-12-17T10:00:00Z", null, null);
    insertEvent("execution-alpha", 1, "run_started", null);

    assertThrows(
        DataAccessException.class,
        () ->
            jdbcTemplate.update(
                """
                DELETE FROM agent_execution_events
                WHERE execution_id = ?
                """,
                "execution-alpha"));
  }

  @Test
  void preservesVersionThreeWhitespaceMessageDeltaCompatibility() {
    insertDefinition("agent-alpha", "Research Agent");
    insertExecution(
        "execution-alpha", "agent-alpha", "running", "2026-12-17T10:00:00Z", null, null);

    insertEvent("execution-alpha", 1, "message_delta", "   ");

    Integer count =
        jdbcTemplate.queryForObject(
            """
            SELECT COUNT(*)
            FROM agent_execution_events
            WHERE execution_id = ?
            """,
            Integer.class,
            "execution-alpha");

    assertEquals(1, count);
  }

  @Test
  void reportsNoForeignKeyViolationsInValidFixture() {
    Integer violations =
        jdbcTemplate.queryForObject("SELECT COUNT(*) FROM pragma_foreign_key_check", Integer.class);

    assertEquals(0, violations);
  }

  @Test
  void fixtureHasExpectedAgentAndExecutionTables() {
    Integer tableCount =
        jdbcTemplate.queryForObject(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table'
              AND name IN (
                  'agent_definitions',
                  'agent_executions',
                  'agent_execution_events'
              )
            """,
            Integer.class);

    assertEquals(3, tableCount);
    assertTrue(indexCount("agent_execution_events") > 0);
  }

  private int indexCount(String tableName) {
    Integer count =
        jdbcTemplate.queryForObject(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'index'
              AND tbl_name = ?
              AND name NOT LIKE 'sqlite_%'
            """,
            Integer.class, tableName);

    return count == null ? 0 : count;
  }

  private void insertDefinition(String agentId, String name) {
    jdbcTemplate.update(
        """
        INSERT INTO agent_definitions (
            agent_id, name, description, instructions,
            model_json, tool_policy_json, status, version,
            created_at, updated_at
        ) VALUES (?, ?, '', '', '{}', '{}', 'active', 1, ?, ?)
        """,
        agentId,
        name,
        "2026-12-17T10:00:00Z",
        "2026-12-17T10:00:00Z");
  }

  private void insertExecution(
      String executionId,
      String agentId,
      String state,
      String createdAt,
      String finishedAt,
      String error) {

    jdbcTemplate.update(
        """
        INSERT INTO agent_executions (
            execution_id, agent_id, state,
            created_at, updated_at, started_at,
            finished_at, error
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        executionId,
        agentId,
        state,
        createdAt,
        createdAt,
        createdAt,
        finishedAt,
        error);
  }

  private void insertEvent(String executionId, int sequence, String event, String content) {

    jdbcTemplate.update(
        """
        INSERT INTO agent_execution_events (
            execution_id, sequence, event, content, occurred_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        executionId,
        sequence,
        event,
        content,
        "2026-12-17T10:00:01Z");
  }
}
