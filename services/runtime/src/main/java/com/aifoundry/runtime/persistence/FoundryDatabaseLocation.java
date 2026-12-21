package com.aifoundry.runtime.persistence;

import java.nio.file.Path;

public record FoundryDatabaseLocation(Path databaseFile) {

  public FoundryDatabaseLocation {
    if (databaseFile == null || !databaseFile.isAbsolute()) {
      throw new IllegalArgumentException("Database file must be an absolute path.");
    }

    databaseFile = databaseFile.normalize();
  }
}
