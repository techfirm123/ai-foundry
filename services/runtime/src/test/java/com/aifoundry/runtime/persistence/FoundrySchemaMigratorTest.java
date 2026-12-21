package com.aifoundry.runtime.persistence;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.aifoundry.runtime.persistence.agent.FoundrySchemaV3TestFixture;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

class FoundrySchemaMigratorTest {

  @TempDir Path temporaryDirectory;

  private Path databaseFile;
  private DriverManagerDataSource dataSource;
  private JdbcTemplate jdbcTemplate;
  private FoundrySchemaMigrator migrator;

  @BeforeEach
  void setUp() {
    databaseFile = temporaryDirectory.resolve("foundry.sqlite3");

    dataSource = new DriverManagerDataSource();
    dataSource.setDriverClassName("org.sqlite.JDBC");
    dataSource.setUrl("jdbc:sqlite:" + databaseFile);

    jdbcTemplate = new JdbcTemplate(dataSource);

    FoundrySchemaV3TestFixture.create(jdbcTemplate);
    seedExistingAgentData();

    migrator =
        new FoundrySchemaMigrator(
            jdbcTemplate,
            dataSource,
            new FoundryDatabaseLocation(databaseFile),
            new DataSourceTransactionManager(dataSource));
  }

  @AfterEach
  void tearDown() throws Exception {
    if (dataSource instanceof AutoCloseable closeable) {
      closeable.close();
    }
  }

  @Test
  void migratesVersionThreeAndPreservesExistingAgentData() throws Exception {
    migrator.migrate();

    assertEquals(4, schemaVersion());

    assertEquals(1, count("agent_definitions"));
    assertEquals(1, count("agent_executions"));
    assertEquals(1, count("agent_execution_events"));

    assertEquals(
        "agent-alpha",
        jdbcTemplate.queryForObject("SELECT agent_id FROM agent_definitions", String.class));

    assertEquals(
        "execution-alpha",
        jdbcTemplate.queryForObject("SELECT execution_id FROM agent_executions", String.class));

    assertEquals(
        "Research started",
        jdbcTemplate.queryForObject("SELECT content FROM agent_execution_events", String.class));

    assertEquals(0, count("conversations"));
    assertEquals(0, count("conversation_messages"));

    assertEquals(0, foreignKeyViolationCount());

    List<Path> backups = findBackups();
    assertEquals(1, backups.size());
    assertTrue(Files.size(backups.getFirst()) > 0);
  }

  @Test
  void createsRequiredConversationIndexes() {
    migrator.migrate();

    assertTrue(indexExists("idx_conversations_updated"));
    assertTrue(indexExists("idx_conversation_messages_sequence"));
  }

  @Test
  void isIdempotentForVersionFourDatabase() throws Exception {
    migrator.migrate();

    int backupCountBefore = findBackups().size();

    migrator.migrate();

    assertEquals(4, schemaVersion());
    assertEquals(backupCountBefore, findBackups().size());
  }

  @Test
  void createsBackupWithOriginalSchemaVersion() throws Exception {
    migrator.migrate();

    Path backup = findBackups().getFirst();

    try (var connection = java.sql.DriverManager.getConnection("jdbc:sqlite:" + backup);
        var statement = connection.createStatement();
        var result = statement.executeQuery("PRAGMA user_version")) {

      assertTrue(result.next());
      assertEquals(3, result.getInt(1));
    }

    try (var connection = java.sql.DriverManager.getConnection("jdbc:sqlite:" + backup);
        var statement = connection.createStatement();
        var result = statement.executeQuery("PRAGMA integrity_check")) {

      assertTrue(result.next());
      assertEquals("ok", result.getString(1));
    }
  }

  @Test
  void doesNotCreateConversationRowsDuringMigration() {
    migrator.migrate();

    assertEquals(0, count("conversations"));
    assertEquals(0, count("conversation_messages"));
  }

  private void seedExistingAgentData() {
    jdbcTemplate.update(
        """
        INSERT INTO agent_definitions (
            agent_id, name, description, instructions,
            model_json, tool_policy_json, status, version,
            created_at, updated_at
        ) VALUES (?, ?, '', '', '{}', '{}', 'active', 1, ?, ?)
        """,
        "agent-alpha",
        "Research Agent",
        "2026-12-17T10:00:00Z",
        "2026-12-17T10:00:00Z");

    jdbcTemplate.update(
        """
        INSERT INTO agent_executions (
            execution_id, agent_id, state,
            created_at, updated_at, started_at,
            finished_at, error
        ) VALUES (?, ?, 'completed', ?, ?, ?, ?, NULL)
        """,
        "execution-alpha",
        "agent-alpha",
        "2026-12-17T10:00:00Z",
        "2026-12-17T10:05:00Z",
        "2026-12-17T10:00:01Z",
        "2026-12-17T10:05:00Z");

    jdbcTemplate.update(
        """
        INSERT INTO agent_execution_events (
            execution_id, sequence, event, state, content, occurred_at
        ) VALUES (?, 1, 'message_delta', 'completed', ?, ?)
        """,
        "execution-alpha",
        "Research started",
        "2026-12-17T10:00:02Z");
  }

  private int schemaVersion() {
    return jdbcTemplate.queryForObject("PRAGMA user_version", Integer.class);
  }

  private int count(String table) {
    return jdbcTemplate.queryForObject("SELECT COUNT(*) FROM " + table, Integer.class);
  }

  private int foreignKeyViolationCount() {
    return jdbcTemplate.queryForObject(
        "SELECT COUNT(*) FROM pragma_foreign_key_check", Integer.class);
  }

  private boolean indexExists(String name) {
    return Boolean.TRUE.equals(
        jdbcTemplate.queryForObject(
            "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='index' AND name=?)",
            Boolean.class,
            name));
  }

  private List<Path> findBackups() throws Exception {
    try (var files = Files.list(temporaryDirectory)) {
      return files
          .filter(path -> path.getFileName().toString().contains(".backup-v3-to-v4-"))
          .toList();
    }
  }
}
