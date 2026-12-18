package com.aifoundry.runtime.api;

import com.aifoundry.runtime.persistence.agent.AgentDefinitionRepository;
import com.aifoundry.runtime.persistence.agent.AgentDefinitionStatus;
import java.util.List;
import java.util.Locale;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/agents")
public class AgentController {

  private final AgentDefinitionRepository repository;

  public AgentController(AgentDefinitionRepository repository) {
    this.repository = repository;
  }

  @GetMapping
  public AgentListResponse listAgents(
      @RequestParam(required = false) String status,
      @RequestParam(defaultValue = "100") int limit,
      @RequestParam(defaultValue = "0") int offset) {

    AgentDefinitionStatus parsedStatus = parseStatus(status);

    List<AgentDefinitionResponse> items =
        repository.findAll(parsedStatus, limit, offset).stream()
            .map(AgentDefinitionResponse::from)
            .toList();

    return new AgentListResponse(items, limit, offset);
  }

  private static AgentDefinitionStatus parseStatus(String status) {
    if (status == null || status.isBlank()) {
      return null;
    }

    try {
      return AgentDefinitionStatus.valueOf(status.trim().toUpperCase(Locale.ROOT));
    } catch (IllegalArgumentException exception) {
      throw new IllegalArgumentException("status must be one of: draft, active, archived.");
    }
  }
}
