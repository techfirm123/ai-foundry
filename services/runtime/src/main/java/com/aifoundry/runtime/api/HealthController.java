package com.aifoundry.runtime.api;

import java.time.Instant;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1")
public class HealthController {

  private final String applicationName;
  private final String version;

  public HealthController(
      @Value("${spring.application.name}") String applicationName,
      @Value("${foundry.runtime.version}") String version) {
    this.applicationName = applicationName;
    this.version = version;
  }

  @GetMapping("/health")
  public ResponseEntity<HealthResponse> health() {
    HealthResponse response = new HealthResponse("UP", applicationName, version, Instant.now());

    return ResponseEntity.ok(response);
  }
}
