package com.aifoundry.runtime.persistence.agent;

public enum AgentDefinitionStatus {
  DRAFT,
  ACTIVE,
  ARCHIVED;

  public static AgentDefinitionStatus fromDatabase(String value) {
    return valueOf(value.toUpperCase());
  }
}
