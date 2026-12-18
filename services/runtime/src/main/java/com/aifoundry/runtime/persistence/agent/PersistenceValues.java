package com.aifoundry.runtime.persistence.agent;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

final class PersistenceValues {

  private PersistenceValues() {}

  static OffsetDateTime timestamp(ResultSet resultSet, String column) throws SQLException {
    String value = resultSet.getString(column);
    return value == null ? null : OffsetDateTime.parse(value);
  }

  static JsonNode json(JsonMapper jsonMapper, ResultSet resultSet, String column)
      throws SQLException {

    String value = resultSet.getString(column);

    try {
      return jsonMapper.readTree(value);
    } catch (RuntimeException exception) {
      throw new IllegalStateException(
          "Invalid JSON in Foundry database column: " + column, exception);
    }
  }
}
