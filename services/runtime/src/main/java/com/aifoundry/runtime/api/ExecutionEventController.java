package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentExecutionEventRepository;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/executions/{executionId}/events")
public class ExecutionEventController {

  private final AgentExecutionEventRepository repository;

  public ExecutionEventController(AgentExecutionEventRepository repository) {
    this.repository = repository;
  }

  @GetMapping
  public ExecutionEventListResponse listEvents(
      @PathVariable String executionId,
      @RequestParam(defaultValue = "0") int afterSequence,
      @RequestParam(defaultValue = "500") int limit) {

    List<ExecutionEventResponse> items =
        repository.findByExecutionId(executionId, afterSequence, limit).stream()
            .map(ExecutionEventResponse::from)
            .toList();

    return new ExecutionEventListResponse(executionId, afterSequence, items, limit);
  }
}
