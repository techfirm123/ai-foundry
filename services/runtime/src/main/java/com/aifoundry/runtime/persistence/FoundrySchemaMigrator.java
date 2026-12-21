package com.aifoundry.runtime.persistence;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.UUID;
import javax.sql.DataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Component
@Order(0)
public class FoundrySchemaMigrator implements ApplicationRunner {

  private static final Logger log = LoggerFactory.getLogger(FoundrySchemaMigrator.class);

  private static final int SOURCE_VERSION = 3;
  private static final int TARGET_VERSION = 4;

  private final JdbcTemplate jdbcTemplate;
  private final DataSource dataSource;
  private final FoundryDatabaseLocation databaseLocation;
  private final TransactionTemplate transactionTemplate;

  public FoundrySchemaMigrator(
      JdbcTemplate jdbcTemplate,
      DataSource dataSource,
      FoundryDatabaseLocation databaseLocation,
      PlatformTransactionManager transactionManager) {

    this.jdbcTemplate = jdbcTemplate;
    this.dataSource = dataSource;
    this.databaseLocation = databaseLocation;
    this.transactionTemplate = new TransactionTemplate(transactionManager);
  }

  @Override
  public void run(ApplicationArguments args) {
    migrate();
  }

  public void migrate() {
    Integer version = jdbcTemplate.queryForObject("PRAGMA user_version", Integer.class);

    if (version != null && version == TARGET_VERSION) {
      log.info("Foundry database schema version {} is already current.", TARGET_VERSION);
      return;
    }

    if (version == null || version != SOURCE_VERSION) {
      throw new IllegalStateException(
          "Cannot migrate Foundry database schema version "
              + version
              + ". Expected version "
              + SOURCE_VERSION
              + " or "
              + TARGET_VERSION
              + ".");
    }

    Path backup = createAndVerifyBackup();

    transactionTemplate.executeWithoutResult(status -> {
      createConversationTables();
      jdbcTemplate.execute("PRAGMA user_version = " + TARGET_VERSION);
    });

    log.info(
        "Foundry database migrated from schema version {} to {}. Backup: {}",
        SOURCE_VERSION,
        TARGET_VERSION,
        backup);
  }

  private Path createAndVerifyBackup() {
    Path databaseFile = databaseLocation.databaseFile();

    try {
      Path backup =
          databaseFile.resolveSibling(
              databaseFile.getFileName()
                  + ".backup-v3-to-v4-"
                  + Instant.now().toString().replace(":", "-")
                  + "-"
                  + UUID.randomUUID()
                  + ".sqlite3");

      try (var connection = dataSource.getConnection();
          var statement = connection.createStatement()) {

        statement.execute("PRAGMA wal_checkpoint(FULL)");

        String destination = backup.toString().replace("'", "''");
        statement.execute("VACUUM INTO '" + destination + "'");
      }

      if (!Files.isRegularFile(backup) || Files.size(backup) == 0) {
        throw new IllegalStateException("SQLite backup was not created successfully.");
      }

      verifyBackup(backup);

      return backup;

    } catch (Exception exception) {
      throw new IllegalStateException(
          "Foundry database backup failed. Schema migration has been aborted.", exception);
    }
  }

  private void verifyBackup(Path backup) throws Exception {
    try (var connection = java.sql.DriverManager.getConnection("jdbc:sqlite:" + backup);
        var statement = connection.createStatement();
        var result = statement.executeQuery("PRAGMA integrity_check")) {

      if (!result.next() || !"ok".equalsIgnoreCase(result.getString(1))) {
        throw new IllegalStateException("SQLite backup integrity check failed.");
      }

      if (result.next()) {
        throw new IllegalStateException("SQLite backup integrity check returned unexpected rows.");
      }
    }

    try (var connection = java.sql.DriverManager.getConnection("jdbc:sqlite:" + backup);
        var statement = connection.createStatement();
        var result = statement.executeQuery("PRAGMA user_version")) {

      if (!result.next() || result.getInt(1) != SOURCE_VERSION) {
        throw new IllegalStateException("SQLite backup has an unexpected schema version.");
      }
    }
  }

  private void createConversationTables() {
    jdbcTemplate.execute(
        """
        CREATE TABLE conversations (
            conversation_id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL
                CHECK (
                    length(trim(title)) > 0
                    AND length(title) <= 200
                ),
            model TEXT NOT NULL
                CHECK (
                    length(trim(model)) > 0
                    AND length(model) <= 256
                ),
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
            role TEXT NOT NULL
                CHECK (role IN ('system', 'user', 'assistant')),
            content TEXT NOT NULL
                CHECK (length(content) <= 1000000),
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
  }
}
