package com.aifoundry.runtime.provider;

public record ModelDetails(
    String format, String family, String parameterSize, String quantizationLevel) {}
