package com.aifoundry.runtime.provider;

public record GenerationOptions(
    double temperature, double topP, int topK, Integer seed, int numPredict) {

  public GenerationOptions {
    if (!Double.isFinite(temperature) || temperature < 0.0 || temperature > 2.0) {
      throw new IllegalArgumentException("Temperature must be between 0 and 2.");
    }

    if (!Double.isFinite(topP) || topP <= 0.0 || topP > 1.0) {
      throw new IllegalArgumentException("Top-p must be greater than 0 and at most 1.");
    }

    if (topK < 0 || topK > 1000) {
      throw new IllegalArgumentException("Top-k must be between 0 and 1000.");
    }

    if (seed != null && seed < 0) {
      throw new IllegalArgumentException("Seed must be zero or greater.");
    }

    if (numPredict < 1 || numPredict > 32768) {
      throw new IllegalArgumentException("Maximum output tokens must be between 1 and 32768.");
    }
  }

  public static GenerationOptions defaults() {
    return new GenerationOptions(0.7, 0.9, 40, null, 512);
  }
}
