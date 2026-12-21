package com.aifoundry.runtime.provider;

public record ModelInfo(
    String name, String model, Long size, String digest, String modifiedAt, ModelDetails details) {}
