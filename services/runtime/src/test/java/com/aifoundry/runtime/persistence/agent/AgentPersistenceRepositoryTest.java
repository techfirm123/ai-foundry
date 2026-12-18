package com.aifoundry.runtime.persistence.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Path;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import tools.jackson.databind.json.JsonMapper;

class AgentPersistenceRepositoryTest {

  @TempDir Path temporaryDirectory;

  private JdbcTemplate jdbcTemplate;
  private AgentDefinitionRepository definitionRepository;
  private AgentExecutionRepository executionRepository;
  private AgentExecutionEventRepository eventRepository;

  @BeforeEach
  void setUp() throws SQLException {
    Path databaseFile = temporaryDirectory.resolve("foundry-test.sqlite3");

    DriverManagerDataSource dataSource = new DriverManagerDataSource();
    dataSource.setDriverClassName("org.sqlite.JDBC");
    dataSource.setUrl("jdbc:sqlite:" + databaseFile);

    jdbcTemplate = new JdbcTemplate(dataSource);

    createSchema();

    definitionRepository =
        new AgentDefinitionRepository(jdbcTemplate, JsonMapper.builder().build());
    executionRepository = new AgentExecutionRepository(jdbcTemplate);
    eventRepository = new AgentExecutionEventRepository(jdbcTemplate);

    seedDefinitions();
    seedExecutions();
    seedEvents();
  }

  @Test
  void findsAgentDefinitionByIdAndMapsJsonAndTimestamps() {
    Optional<AgentDefinition> result = definitionRepository.findById("agent-alpha");

    assertTrue(result.isPresent());

    AgentDefinition definition = result.orElseThrow();

    assertEquals("agent-alpha", definition.agentId());
    assertEquals("Research Specialist", definition.name());
    assertEquals(AgentDefinitionStatus.ACTIVE, definition.status());
    assertEquals(2, definition.version());
    assertEquals("\"ollama\"", definition.model().get("provider").toString());
    assertEquals("\"require_all\"", definition.toolPolicy().get("approval_mode").toString());
    assertNotNull(definition.createdAt());
    assertNotNull(definition.updatedAt());
  }

  @Test
  void returnsEmptyWhenAgentDefinitionDoesNotExist() {
    assertTrue(definitionRepository.findById("missing-agent").isEmpty());
  }

  @Test
  void filtersAndOrdersAgentDefinitionsWithPagination() {
    List<AgentDefinition> activeDefinitions =
        definitionRepository.findAll(AgentDefinitionStatus.ACTIVE, 10, 0);

    assertEquals(2, activeDefinitions.size());
    assertEquals("agent-alpha", activeDefinitions.get(0).agentId());
    assertEquals("agent-gamma", activeDefinitions.get(1).agentId());

    List<AgentDefinition> secondPage = definitionRepository.findAll(null, 1, 1);

    assertEquals(1, secondPage.size());
    assertEquals("agent-gamma", secondPage.get(0).agentId());
  }

  @Test
  void validatesAgentDefinitionPagination() {
    assertThrows(IllegalArgumentException.class, () -> definitionRepository.findAll(null, 0, 0));

    assertThrows(IllegalArgumentException.class, () -> definitionRepository.findAll(null, 201, 0));

    assertThrows(IllegalArgumentException.class, () -> definitionRepository.findAll(null, 10, -1));
  }

  @Test
  void findsExecutionByIdAndMapsNullableTimestamps() {
    Optional<AgentExecution> result = executionRepository.findById("execution-alpha");

    assertTrue(result.isPresent());

    AgentExecution execution = result.orElseThrow();

    assertEquals("execution-alpha", execution.executionId());
    assertEquals("agent-alpha", execution.agentId());
    assertEquals(AgentExecutionState.COMPLETED, execution.state());
    assertNotNull(execution.startedAt());
    assertNotNull(execution.finishedAt());
    assertEquals(null, execution.error());
  }

  @Test
  void returnsEmptyWhenExecutionDoesNotExist() {
    assertTrue(executionRepository.findById("missing-execution").isEmpty());
  }

  @Test
  void filtersExecutionsByAgentAndState() {
    List<AgentExecution> byAgent = executionRepository.findAll("agent-alpha", null, 10, 0);

    assertEquals(2, byAgent.size());
    assertEquals("execution-alpha", byAgent.get(0).executionId());
    assertEquals("execution-beta", byAgent.get(1).executionId());

    List<AgentExecution> byState =
        executionRepository.findAll(null, AgentExecutionState.COMPLETED, 10, 0);

    assertEquals(1, byState.size());
    assertEquals("execution-alpha", byState.get(0).executionId());

    List<AgentExecution> byBoth =
        executionRepository.findAll("agent-alpha", AgentExecutionState.COMPLETED, 10, 0);

    assertEquals(1, byBoth.size());
    assertEquals("execution-alpha", byBoth.get(0).executionId());
  }

  @Test
  void paginatesExecutionsInDeterministicOrder() {
    List<AgentExecution> firstPage = executionRepository.findAll(null, null, 1, 0);

    List<AgentExecution> secondPage = executionRepository.findAll(null, null, 1, 1);

    assertEquals(1, firstPage.size());
    assertEquals(1, secondPage.size());
    assertEquals("execution-alpha", firstPage.get(0).executionId());
    assertEquals("execution-beta", secondPage.get(0).executionId());
  }

  @Test
  void validatesExecutionPagination() {
    assertThrows(
        IllegalArgumentException.class, () -> executionRepository.findAll(null, null, 0, 0));

    assertThrows(
        IllegalArgumentException.class, () -> executionRepository.findAll(null, null, 201, 0));

    assertThrows(
        IllegalArgumentException.class, () -> executionRepository.findAll(null, null, 10, -1));
  }

  @Test
  void retrievesEventsInSequenceOrder() {
    List<AgentExecutionEvent> events = eventRepository.findByExecutionId("execution-alpha", 0, 100);

    assertEquals(3, events.size());
    assertEquals(1, events.get(0).sequence());
    assertEquals(2, events.get(1).sequence());
    assertEquals(3, events.get(2).sequence());

    assertEquals(AgentEventType.RUN_STARTED, events.get(0).event());
    assertEquals(AgentEventType.MESSAGE_DELTA, events.get(1).event());
    assertEquals(AgentEventType.RUN_COMPLETED, events.get(2).event());

    assertEquals("Research started", events.get(1).content());
  }

  @Test
  void retrievesEventsAfterRequestedSequence() {
    List<AgentExecutionEvent> events = eventRepository.findByExecutionId("execution-alpha", 1, 100);

    assertEquals(2, events.size());
    assertEquals(2, events.get(0).sequence());
    assertEquals(3, events.get(1).sequence());
  }

  @Test
  void limitsNumberOfRetrievedEvents() {
    List<AgentExecutionEvent> events = eventRepository.findByExecutionId("execution-alpha", 0, 2);

    assertEquals(2, events.size());
    assertEquals(1, events.get(0).sequence());
    assertEquals(2, events.get(1).sequence());
  }

  @Test
  void returnsEmptyEventsWhenExecutionHasNoMatchingEvents() {
    List<AgentExecutionEvent> events = eventRepository.findByExecutionId("execution-beta", 0, 100);

    assertTrue(events.isEmpty());
  }

  @Test
  void rejectsEventsForUnknownExecution() {
    assertThrows(
        AgentExecutionEventRepository.ExecutionNotFoundException.class,
        () -> eventRepository.findByExecutionId("missing-execution", 0, 100));
  }

  @Test
  void validatesEventPagination() {
    assertThrows(
        IllegalArgumentException.class,
        () -> eventRepository.findByExecutionId("execution-alpha", -1, 10));

    assertThrows(
        IllegalArgumentException.class,
        () -> eventRepository.findByExecutionId("execution-alpha", 0, 0));

    assertThrows(
        IllegalArgumentException.class,
        () -> eventRepository.findByExecutionId("execution-alpha", 0, 1001));
  }

  private void createSchema() {
    FoundrySchemaV3TestFixture.create(jdbcTemplate);
  }

  private void seedDefinitions() {
    insertDefinition(
        "agent-alpha",
        "Research Specialist",
        "active",
        2,
        "2026-12-17T12:00:00Z",
        "2026-12-17T14:00:00Z");

    insertDefinition(
        "agent-beta", "Draft Agent", "draft", 1, "2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z");

    insertDefinition(
        "agent-gamma",
        "Analysis Agent",
        "active",
        1,
        "2026-12-17T09:00:00Z",
        "2026-12-17T13:00:00Z");
  }

  private void insertDefinition(
      String agentId, String name, String status, int version, String createdAt, String updatedAt) {

    jdbcTemplate.update(
        """
        INSERT INTO agent_definitions (
            agent_id, name, description, instructions,
            model_json, tool_policy_json, status, version,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        agentId,
        name,
        "Test description",
        "Test instructions",
        "{\"provider\":\"ollama\",\"model\":\"test-model\"}",
        "{\"approval_mode\":\"require_all\"}",
        status,
        version,
        createdAt,
        updatedAt);
  }

  private void seedExecutions() {
    insertExecution(
        "execution-alpha",
        "agent-alpha",
        "completed",
        "2026-12-17T14:00:00Z",
        "2026-12-17T14:05:00Z",
        "2026-12-17T14:00:01Z",
        "2026-12-17T14:05:00Z",
        null);

    insertExecution(
        "execution-beta",
        "agent-alpha",
        "running",
        "2026-12-17T13:00:00Z",
        "2026-12-17T13:02:00Z",
        "2026-12-17T13:00:01Z",
        null,
        null);

    insertExecution(
        "execution-gamma",
        "agent-gamma",
        "failed",
        "2026-12-17T12:00:00Z",
        "2026-12-17T12:10:00Z",
        "2026-12-17T12:00:01Z",
        "2026-12-17T12:10:00Z",
        "Test failure");
  }

  private void insertExecution(
      String executionId,
      String agentId,
      String state,
      String createdAt,
      String updatedAt,
      String startedAt,
      String finishedAt,
      String error) {

    jdbcTemplate.update(
        """
        INSERT INTO agent_executions (
            execution_id, agent_id, state, created_at, updated_at,
            started_at, finished_at, error
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        executionId,
        agentId,
        state,
        createdAt,
        updatedAt,
        startedAt,
        finishedAt,
        error);
  }

  private void seedEvents() {
    insertEvent("execution-alpha", 1, "run_started", "running", null, "2026-12-17T14:00:01Z");

    insertEvent(
        "execution-alpha", 2, "message_delta", null, "Research started", "2026-12-17T14:00:02Z");

    insertEvent("execution-alpha", 3, "run_completed", "completed", null, "2026-12-17T14:05:00Z");
  }

  private void insertEvent(
      String executionId,
      int sequence,
      String event,
      String state,
      String content,
      String occurredAt) {

    jdbcTemplate.update(
        """
        INSERT INTO agent_execution_events (
            execution_id, sequence, event, state, content, occurred_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        executionId,
        sequence,
        event,
        state,
        content,
        occurredAt);
  }
}
