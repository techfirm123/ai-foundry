package com.aifoundry.runtime.persistence;

import com.zaxxer.hikari.HikariDataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import javax.sql.DataSource;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class DatabaseConfiguration {

  private static final String APPLICATION_DIRECTORY = "com.aifoundry.desktop";
  private static final String DATABASE_FILENAME = "foundry.sqlite3";

  @Bean
  public FoundryDatabaseLocation foundryDatabaseLocation() {
    return new FoundryDatabaseLocation(resolveDatabaseFile());
  }

  @Bean
  public DataSource dataSource(FoundryDatabaseLocation location) {
    Path databaseFile = location.databaseFile();

    if (!Files.isRegularFile(databaseFile)) {
      throw new IllegalStateException(
          "The existing Foundry database was not found at: "
              + databaseFile
              + ". Database creation is disabled during this migration.");
    }

    HikariDataSource dataSource = new HikariDataSource();
    dataSource.setPoolName("FoundrySQLitePool");
    dataSource.setDriverClassName("org.sqlite.JDBC");
    dataSource.setJdbcUrl("jdbc:sqlite:" + databaseFile);
    dataSource.setMaximumPoolSize(1);
    dataSource.setMinimumIdle(0);
    dataSource.setConnectionTimeout(10000);
    dataSource.setConnectionInitSql("PRAGMA foreign_keys = ON");

    return dataSource;
  }

  private Path resolveDatabaseFile() {
    String configuredDirectory = System.getenv("FOUNDRY_DATA_DIR");

    Path dataDirectory;

    if (configuredDirectory != null && !configuredDirectory.isBlank()) {
      dataDirectory = Path.of(configuredDirectory).normalize();

      if (!dataDirectory.isAbsolute()) {
        throw new IllegalStateException("FOUNDRY_DATA_DIR must be an absolute path.");
      }
    } else {
      dataDirectory = resolveDefaultDataDirectory();
    }

    return dataDirectory.resolve(DATABASE_FILENAME).toAbsolutePath().normalize();
  }

  private Path resolveDefaultDataDirectory() {
    String osName = System.getProperty("os.name", "").toLowerCase(Locale.ROOT);
    String userHome = System.getProperty("user.home");

    if (osName.contains("mac")) {
      return Path.of(userHome, "Library", "Application Support", APPLICATION_DIRECTORY);
    }

    if (osName.contains("win")) {
      String appData = System.getenv("APPDATA");

      Path roamingDirectory =
          appData != null && !appData.isBlank()
              ? Path.of(appData)
              : Path.of(userHome, "AppData", "Roaming");

      return roamingDirectory.resolve(APPLICATION_DIRECTORY);
    }

    String xdgDataHome = System.getenv("XDG_DATA_HOME");

    Path dataHome =
        xdgDataHome != null && !xdgDataHome.isBlank()
            ? Path.of(xdgDataHome)
            : Path.of(userHome, ".local", "share");

    if (!dataHome.isAbsolute()) {
      throw new IllegalStateException("XDG_DATA_HOME must be an absolute path.");
    }

    return dataHome.resolve(APPLICATION_DIRECTORY);
  }
}
