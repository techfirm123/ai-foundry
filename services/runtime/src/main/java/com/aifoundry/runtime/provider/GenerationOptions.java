package com.aifoundry.runtime.provider;

public record GenerationOptions(
    Double temperature, Double topP, Integer topK, Integer seed, Integer numPredict) {

  public GenerationOptions {
    temperature = temperature == null ? 0.7 : temperature;
    topP = topP == null ? 0.9 : topP;
    topK = topK == null ? 40 : topK;
    numPredict = numPredict == null ? 512 : numPredict;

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
