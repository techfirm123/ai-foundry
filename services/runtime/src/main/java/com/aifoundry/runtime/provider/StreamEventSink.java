package com.aifoundry.runtime.provider;

import java.io.IOException;
import java.util.Map;

@FunctionalInterface
public interface StreamEventSink {

  void send(Map<String, Object> event) throws IOException;
}
