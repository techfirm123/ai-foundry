package com.aifoundry.runtime.provider;

public record ProviderDescriptor(
    String providerId, String displayName, String type, String baseUrl) {}
