package com.aifoundry.runtime.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.forwardedUrl;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.aifoundry.runtime.persistence.agent.FoundrySchemaV3TestFixture;
import com.zaxxer.hikari.HikariDataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.core.env.Environment;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

@SpringBootTest(properties = {"server.port=8080", "foundry.runtime.open-browser=false"})
@AutoConfigureMockMvc
@Import(HealthControllerTest.TestDatabaseConfiguration.class)
class HealthControllerTest {

  private static final String ALLOWED_HOST = "127.0.0.1:8080";
  private static final String ALLOWED_ORIGIN = "http://127.0.0.1:8080";

  @Autowired private MockMvc mockMvc;

  @Autowired private Environment environment;

  @Test
  void shouldReturnHealthyRuntime() throws Exception {
    mockMvc
        .perform(get("/api/v1/health").header("Host", ALLOWED_HOST))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.status").value("UP"))
        .andExpect(jsonPath("$.service").value("foundry-runtime"))
        .andExpect(jsonPath("$.version").value("0.1.0"))
        .andExpect(jsonPath("$.timestamp").exists());
  }

  @Test
  void shouldServeFrontendForRootPath() throws Exception {
    mockMvc
        .perform(get("/").header("Host", ALLOWED_HOST))
        .andExpect(status().isOk())
        .andExpect(forwardedUrl("/index.html"));
  }

  @Test
  void shouldServeFrontendForBrowserNavigation() throws Exception {
    mockMvc
        .perform(get("/workspace").header("Host", ALLOWED_HOST))
        .andExpect(status().isOk())
        .andExpect(forwardedUrl("/index.html"));
  }

  @Test
  void shouldServeFrontendIndexAsStaticResource() throws Exception {
    mockMvc
        .perform(get("/index.html").header("Host", ALLOWED_HOST))
        .andExpect(status().isOk())
        .andExpect(content().contentTypeCompatibleWith(MediaType.TEXT_HTML))
        .andExpect(
            content().string(org.hamcrest.Matchers.containsString("<div id=\"root\"></div>")))
        .andExpect(content().string(org.hamcrest.Matchers.containsString("/assets/")));
  }

  @Test
  void shouldRejectUnexpectedHost() throws Exception {
    mockMvc.perform(get("/").header("Host", "attacker.example")).andExpect(status().isForbidden());
  }

  @Test
  void shouldRejectCrossOriginSessionBootstrap() throws Exception {
    mockMvc
        .perform(
            post("/api/v1/session")
                .header("Host", ALLOWED_HOST)
                .header("Origin", "https://attacker.example"))
        .andExpect(status().isForbidden());
  }

  @Test
  void shouldRejectCrossSiteFetchMetadata() throws Exception {
    mockMvc
        .perform(get("/").header("Host", ALLOWED_HOST).header("Sec-Fetch-Site", "cross-site"))
        .andExpect(status().isForbidden());
  }

  @Test
  void shouldCreateSessionAndEnforceCsrfOnLogout() throws Exception {
    MvcResult bootstrapResult =
        mockMvc
            .perform(
                post("/api/v1/session")
                    .header("Host", ALLOWED_HOST)
                    .header("Origin", ALLOWED_ORIGIN))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.authenticated").value(true))
            .andExpect(jsonPath("$.csrfToken").isNotEmpty())
            .andReturn();

    MockHttpSession session = (MockHttpSession) bootstrapResult.getRequest().getSession(false);

    assertThat(session).isNotNull();

    String responseBody = bootstrapResult.getResponse().getContentAsString();

    Matcher tokenMatcher =
        Pattern.compile("\"csrfToken\"\\s*:\\s*\"([^\"]+)\"").matcher(responseBody);

    assertThat(tokenMatcher.find()).isTrue();

    String csrfToken = tokenMatcher.group(1);

    assertThat(session.getId()).isNotBlank();

    assertThat(
            session.getAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY))
        .isNotNull();

    assertThat(environment.getProperty("server.servlet.session.cookie.name"))
        .isEqualTo("FOUNDRY_SESSION");

    assertThat(environment.getProperty("server.servlet.session.cookie.http-only", Boolean.class))
        .isTrue();

    assertThat(environment.getProperty("server.servlet.session.cookie.same-site"))
        .isEqualTo("strict");

    mockMvc
        .perform(get("/api/v1/session").header("Host", ALLOWED_HOST).session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.authenticated").value(true))
        .andExpect(jsonPath("$.csrfToken").value(csrfToken));

    mockMvc
        .perform(
            delete("/api/v1/session")
                .header("Host", ALLOWED_HOST)
                .header("Origin", ALLOWED_ORIGIN)
                .session(session))
        .andExpect(status().isForbidden());

    mockMvc
        .perform(
            delete("/api/v1/session")
                .header("Host", ALLOWED_HOST)
                .header("Origin", ALLOWED_ORIGIN)
                .header("X-CSRF-TOKEN", csrfToken)
                .session(session))
        .andExpect(status().isNoContent());

    mockMvc
        .perform(get("/api/v1/session").header("Host", ALLOWED_HOST))
        .andExpect(status().isUnauthorized());
  }

  @Test
  void shouldRequireAuthenticationForAgentApi() throws Exception {
    mockMvc
        .perform(get("/api/v1/agents").header("Host", ALLOWED_HOST))
        .andExpect(status().isUnauthorized());
  }

  @Test
  void shouldRequireAuthenticationForExecutionApi() throws Exception {
    mockMvc
        .perform(get("/api/v1/executions").header("Host", ALLOWED_HOST))
        .andExpect(status().isUnauthorized());
  }

  @Test
  void shouldRequireAuthenticationForExecutionEventsApi() throws Exception {
    mockMvc
        .perform(get("/api/v1/executions/execution-alpha/events").header("Host", ALLOWED_HOST))
        .andExpect(status().isUnauthorized());
  }

  @Test
  void shouldListAgentsForAuthenticatedSession() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(get("/api/v1/agents").header("Host", ALLOWED_HOST).session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.limit").value(100))
        .andExpect(jsonPath("$.offset").value(0))
        .andExpect(jsonPath("$.items.length()").value(1))
        .andExpect(jsonPath("$.items[0].agentId").value("agent-alpha"))
        .andExpect(jsonPath("$.items[0].name").value("Research Specialist"))
        .andExpect(jsonPath("$.items[0].status").value("active"))
        .andExpect(jsonPath("$.items[0].model.provider").value("ollama"));
  }

  @Test
  void shouldFilterAgentsByStatus() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/agents")
                .param("status", "active")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.items.length()").value(1))
        .andExpect(jsonPath("$.items[0].status").value("active"));
  }

  @Test
  void shouldRejectInvalidAgentStatus() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/agents")
                .param("status", "unknown")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("BAD_REQUEST"));
  }

  @Test
  void shouldRejectInvalidAgentPagination() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/agents")
                .param("limit", "201")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isBadRequest());
  }

  @Test
  void shouldListExecutionsForAuthenticatedSession() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(get("/api/v1/executions").header("Host", ALLOWED_HOST).session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.limit").value(100))
        .andExpect(jsonPath("$.offset").value(0))
        .andExpect(jsonPath("$.items.length()").value(1))
        .andExpect(jsonPath("$.items[0].executionId").value("execution-alpha"))
        .andExpect(jsonPath("$.items[0].agentId").value("agent-alpha"))
        .andExpect(jsonPath("$.items[0].state").value("completed"));
  }

  @Test
  void shouldFilterExecutionsByAgentAndState() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions")
                .param("agentId", "agent-alpha")
                .param("state", "completed")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.items.length()").value(1))
        .andExpect(jsonPath("$.items[0].executionId").value("execution-alpha"));
  }

  @Test
  void shouldRejectInvalidExecutionState() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions")
                .param("state", "unknown")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isBadRequest())
        .andExpect(jsonPath("$.code").value("BAD_REQUEST"));
  }

  @Test
  void shouldRejectInvalidExecutionPagination() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions")
                .param("offset", "-1")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isBadRequest());
  }

  @Test
  void shouldListExecutionEventsForAuthenticatedSession() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions/execution-alpha/events")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isOk())
        .andExpect(jsonPath("$.executionId").value("execution-alpha"))
        .andExpect(jsonPath("$.afterSequence").value(0))
        .andExpect(jsonPath("$.limit").value(500))
        .andExpect(jsonPath("$.items.length()").value(1))
        .andExpect(jsonPath("$.items[0].sequence").value(1))
        .andExpect(jsonPath("$.items[0].event").value("run_completed"));
  }

  @Test
  void shouldReturnNotFoundForUnknownExecutionEvents() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions/missing-execution/events")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isNotFound())
        .andExpect(jsonPath("$.code").value("EXECUTION_NOT_FOUND"));
  }

  @Test
  void shouldRejectInvalidEventPagination() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/executions/execution-alpha/events")
                .param("afterSequence", "-1")
                .header("Host", ALLOWED_HOST)
                .session(session))
        .andExpect(status().isBadRequest());
  }

  @Test
  void shouldEnforceCsrfOnApiMutationRequests() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            post("/api/v1/agents")
                .header("Host", ALLOWED_HOST)
                .header("Origin", ALLOWED_ORIGIN)
                .session(session))
        .andExpect(status().isForbidden());
  }

  @Test
  void shouldReturnNotFoundForUnknownApiWhenAuthenticated() throws Exception {
    MockHttpSession session = createAuthenticatedSession();

    mockMvc
        .perform(
            get("/api/v1/unknown")
                .header("Host", ALLOWED_HOST)
                .header("Origin", ALLOWED_ORIGIN)
                .session(session))
        .andExpect(status().isNotFound());
  }

  private MockHttpSession createAuthenticatedSession() throws Exception {
    MvcResult result =
        mockMvc
            .perform(
                post("/api/v1/session")
                    .header("Host", ALLOWED_HOST)
                    .header("Origin", ALLOWED_ORIGIN))
            .andExpect(status().isOk())
            .andReturn();

    MockHttpSession session = (MockHttpSession) result.getRequest().getSession(false);

    assertThat(session).isNotNull();

    return session;
  }

  @TestConfiguration(proxyBeanMethods = false)
  static class TestDatabaseConfiguration {

    @Bean
    @Primary
    HikariDataSource testDataSource() throws Exception {
      Path databaseFile = Files.createTempFile("foundry-api-integration-", ".sqlite3");

      HikariDataSource dataSource = new HikariDataSource();
      dataSource.setPoolName("FoundryApiIntegrationTestPool");
      dataSource.setDriverClassName("org.sqlite.JDBC");
      dataSource.setJdbcUrl("jdbc:sqlite:" + databaseFile);
      dataSource.setMaximumPoolSize(1);
      dataSource.setMinimumIdle(0);
      dataSource.setConnectionInitSql("PRAGMA foreign_keys = ON");

      JdbcTemplate jdbcTemplate = new JdbcTemplate(dataSource);

      FoundrySchemaV3TestFixture.create(jdbcTemplate);
      seedDatabase(jdbcTemplate);

      return dataSource;
    }

    private static void seedDatabase(JdbcTemplate jdbcTemplate) {
      jdbcTemplate.update(
          """
          INSERT INTO agent_definitions (
              agent_id, name, description, instructions,
              model_json, tool_policy_json, status, version,
              created_at, updated_at
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
          """,
          "agent-alpha",
          "Research Specialist",
          "Integration test agent",
          "Research carefully",
          "{\"provider\":\"ollama\",\"model\":\"test-model\"}",
          "{\"approval_mode\":\"require_all\"}",
          "active",
          1,
          "2026-12-18T10:00:00Z",
          "2026-12-18T10:00:00Z");

      jdbcTemplate.update(
          """
          INSERT INTO agent_executions (
              execution_id, agent_id, state,
              created_at, updated_at, started_at, finished_at, error
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
          """,
          "execution-alpha",
          "agent-alpha",
          "completed",
          "2026-12-18T10:01:00Z",
          "2026-12-18T10:02:00Z",
          "2026-12-18T10:01:01Z",
          "2026-12-18T10:02:00Z",
          null);

      jdbcTemplate.update(
          """
          INSERT INTO agent_execution_events (
              execution_id, sequence, event, state, occurred_at
          ) VALUES (?, ?, ?, ?, ?)
          """,
          "execution-alpha",
          1,
          "run_completed",
          "completed",
          "2026-12-18T10:02:00Z");
    }
  }
}
