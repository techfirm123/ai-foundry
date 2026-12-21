package com.aifoundry.runtime.provider;

public class ModelNotFoundException extends RuntimeException {

  public ModelNotFoundException(String model) {
    super("The requested model is not installed in Ollama: " + model);
  }
}
