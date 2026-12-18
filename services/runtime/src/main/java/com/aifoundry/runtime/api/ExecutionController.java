package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecutionRepository;
import com.aifoundry.runtime.persistence.agent.AgentExecutionState;
import java.util.List;
import java.util.Locale;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/executions")
public class ExecutionController {

  private final AgentExecutionRepository repository;

  public ExecutionController(AgentExecutionRepository repository) {
    this.repository = repository;
  }

  @GetMapping
  public ExecutionListResponse listExecutions(
      @RequestParam(required = false) String agentId,
      @RequestParam(required = false) String state,
      @RequestParam(defaultValue = "100") int limit,
      @RequestParam(defaultValue = "0") int offset) {

    AgentExecutionState parsedState = parseState(state);

    List<ExecutionResponse> items =
        repository.findAll(agentId, parsedState, limit, offset).stream()
            .map(ExecutionResponse::from)
            .toList();

    return new ExecutionListResponse(items, limit, offset);
  }

  private static AgentExecutionState parseState(String state) {
    if (state == null || state.isBlank()) {
      return null;
    }

    try {
      return AgentExecutionState.valueOf(state.trim().toUpperCase(Locale.ROOT));
    } catch (IllegalArgumentException exception) {
      throw new IllegalArgumentException(
          "state must be one of: queued, preparing, running, "
              + "awaiting_approval, completed, failed, cancelled.");
    }
  }
}
