package com.aifoundry.runtime.provider;

public record ProviderStatus(
    String providerId,
    String displayName,
    String status,
    String baseUrl,
    String version,
    String message) {}
