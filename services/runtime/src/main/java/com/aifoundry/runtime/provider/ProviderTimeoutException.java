package com.aifoundry.runtime.provider;

public class ProviderTimeoutException extends RuntimeException {

  public ProviderTimeoutException() {
    super("Ollama did not complete the inference request before the timeout.");
  }
}
