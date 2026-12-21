package com.aifoundry.runtime.provider;

import java.util.List;

public record ModelListResponse(String providerId, List<ModelInfo> models) {}
