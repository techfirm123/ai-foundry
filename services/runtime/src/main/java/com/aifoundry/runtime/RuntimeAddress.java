package com.aifoundry.runtime;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

@Component
public class RuntimeAddress {

  private final Environment environment;
  private final int configuredPort;

  public RuntimeAddress(Environment environment, @Value("${server.port:0}") int configuredPort) {
    this.environment = environment;
    this.configuredPort = configuredPort;
  }

  public int getPort() {
    return environment.getProperty("local.server.port", Integer.class, configuredPort);
  }

  public String getHost() {
    return "127.0.0.1:" + getPort();
  }

  public String getBaseUrl() {
    return "http://" + getHost();
  }
}
