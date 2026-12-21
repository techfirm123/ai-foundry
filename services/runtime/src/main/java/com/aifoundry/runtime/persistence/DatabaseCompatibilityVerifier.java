package com.aifoundry.runtime.persistence;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
@Order(1)
public class DatabaseCompatibilityVerifier implements ApplicationRunner {

  private static final Logger log = LoggerFactory.getLogger(DatabaseCompatibilityVerifier.class);

  private static final int SUPPORTED_SCHEMA_VERSION = 4;

  private static final Set<String> REQUIRED_TABLES =
      Set.of(
          "agent_definitions",
          "agent_executions",
          "agent_execution_events",
          "conversations",
          "conversation_messages");

  private static final Set<String> REQUIRED_INDEXES =
      Set.of(
          "idx_agent_definitions_status_updated",
          "idx_agent_definitions_updated",
          "idx_agent_executions_agent_created",
          "idx_agent_executions_state_updated",
          "idx_agent_execution_events_execution_sequence",
          "idx_conversations_updated",
          "idx_conversation_messages_sequence");

  private static final Set<String> REQUIRED_TRIGGERS =
      Set.of("trg_agent_execution_events_no_update", "trg_agent_execution_events_no_delete");

  private final JdbcTemplate jdbcTemplate;

  public DatabaseCompatibilityVerifier(JdbcTemplate jdbcTemplate) {
    this.jdbcTemplate = jdbcTemplate;
  }

  @Override
  public void run(ApplicationArguments args) {
    verifySchemaVersion();
    verifySchemaObjects("table", REQUIRED_TABLES);
    verifySchemaObjects("index", REQUIRED_INDEXES);
    verifySchemaObjects("trigger", REQUIRED_TRIGGERS);
    verifyIntegrity();

    log.info(
        "Foundry database compatibility verified successfully. Schema version: {}",
        SUPPORTED_SCHEMA_VERSION);
  }

  private void verifySchemaVersion() {
    Integer schemaVersion = jdbcTemplate.queryForObject("PRAGMA user_version", Integer.class);

    if (schemaVersion == null || schemaVersion != SUPPORTED_SCHEMA_VERSION) {
      throw new IllegalStateException(
          "Unsupported Foundry database schema version: "
              + schemaVersion
              + ". Expected version: "
              + SUPPORTED_SCHEMA_VERSION
              + ".");
    }
  }

  private void verifySchemaObjects(String type, Set<String> requiredNames) {
    List<String> existingNames =
        jdbcTemplate.queryForList(
            "SELECT name FROM sqlite_master WHERE type = ?", String.class, type);

    Set<String> existing = Set.copyOf(existingNames);
    Set<String> missing =
        requiredNames.stream().filter(name -> !existing.contains(name)).collect(Collectors.toSet());

    if (!missing.isEmpty()) {
      throw new IllegalStateException(
          "Foundry database is missing required " + type + " objects: " + missing);
    }
  }

  private void verifyIntegrity() {
    List<String> integrityResults =
        jdbcTemplate.queryForList("PRAGMA integrity_check", String.class);

    if (integrityResults.size() != 1 || !"ok".equalsIgnoreCase(integrityResults.getFirst())) {
      throw new IllegalStateException(
          "Foundry database integrity check failed: " + integrityResults);
    }

    List<Map<String, Object>> foreignKeyViolations =
        jdbcTemplate.queryForList("PRAGMA foreign_key_check");

    if (!foreignKeyViolations.isEmpty()) {
      throw new IllegalStateException(
          "Foundry database contains foreign-key violations: " + foreignKeyViolations);
    }
  }
}
