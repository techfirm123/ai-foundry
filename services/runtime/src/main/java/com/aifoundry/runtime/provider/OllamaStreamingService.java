package com.aifoundry.runtime.provider;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@Service
public class OllamaStreamingService {

  private static final int MAX_LINE_BYTES = 1_048_576;

  private static final Duration DEFAULT_HEADER_TIMEOUT = Duration.ofSeconds(15);
  private static final Duration DEFAULT_TOTAL_TIMEOUT = Duration.ofSeconds(300);
  private static final Duration DEFAULT_IDLE_TIMEOUT = Duration.ofSeconds(60);

  private final ScheduledExecutorService timeoutScheduler;
  private final HttpClient httpClient;
  private final ObjectMapper objectMapper;
  private final String baseUrl;

  private final Duration headerTimeout;
  private final Duration totalTimeout;
  private final Duration idleTimeout;

  @Autowired
  public OllamaStreamingService(
      @Qualifier("ollamaStreamingHttpClient") HttpClient httpClient,
      @Qualifier("streamingTimeoutScheduler") ScheduledExecutorService timeoutScheduler,
      ObjectMapper objectMapper,
      @Value("${foundry.providers.ollama.base-url}") String baseUrl) {

    this(
        httpClient,
        timeoutScheduler,
        objectMapper,
        baseUrl,
        DEFAULT_HEADER_TIMEOUT,
        DEFAULT_TOTAL_TIMEOUT,
        DEFAULT_IDLE_TIMEOUT);
  }

  // Package-private constructor for deterministic timeout integration tests.
  OllamaStreamingService(
      HttpClient httpClient,
      ScheduledExecutorService timeoutScheduler,
      ObjectMapper objectMapper,
      String baseUrl,
      Duration headerTimeout,
      Duration totalTimeout,
      Duration idleTimeout) {

    this.httpClient = httpClient;
    this.timeoutScheduler = timeoutScheduler;
    this.objectMapper = objectMapper;
    this.baseUrl = baseUrl.replaceAll("/+$", "");

    this.headerTimeout = requirePositive(headerTimeout, "Header timeout");
    this.totalTimeout = requirePositive(totalTimeout, "Total timeout");
    this.idleTimeout = requirePositive(idleTimeout, "Idle timeout");
  }

  private static Duration requirePositive(Duration duration, String name) {
    if (duration == null || duration.isZero() || duration.isNegative()) {
      throw new IllegalArgumentException(name + " must be positive.");
    }
    return duration;
  }

  public void stream(
      ChatCompletionRequest request, StreamEventSink eventSink, StreamCancellation cancellation)
      throws IOException {

    try (StreamTimeoutGuard timeoutGuard =
        new StreamTimeoutGuard(timeoutScheduler, cancellation, totalTimeout, idleTimeout)) {

      HttpRequest httpRequest = buildRequest(request);

      CompletableFuture<HttpResponse<InputStream>> future =
          httpClient.sendAsync(httpRequest, HttpResponse.BodyHandlers.ofInputStream());

      cancellation.setRequestFuture(future);

      HttpResponse<InputStream> response = awaitResponse(future, cancellation);

      if (cancellation.shouldStop()) {
        closeBody(response.body());
        return;
      }

      int status = response.statusCode();

      if (status != 200) {
        closeBody(response.body());
        throw providerExceptionForStatus(status, request.model());
      }

      InputStream inputStream = new BufferedInputStream(response.body());
      cancellation.setResponseBody(inputStream);

      if (cancellation.shouldStop()) {
        return;
      }

      sendEvent(eventSink, cancellation, Map.of("type", "start", "model", request.model()));

      boolean completed = false;
      boolean receivedContent = false;

      try {
        while (!cancellation.shouldStop()) {
          String line = readBoundedLine(inputStream, timeoutGuard);

          if (line == null) {
            break;
          }

          if (line.isBlank()) {
            continue;
          }

          JsonNode chunk = parseChunk(line);

          String providerError = optionalText(chunk, "error");

          if (providerError != null) {
            throw new ProviderInferenceException(
                "Ollama could not complete the streaming request.");
          }

          JsonNode message = chunk.path("message");
          String role = optionalText(message, "role");
          String content = optionalTextAllowEmpty(message, "content");

          if (role != null && !"assistant".equals(role)) {
            throw new ProviderInferenceException("Ollama returned an unexpected message role.");
          }

          if (content != null && !content.isEmpty()) {
            sendEvent(eventSink, cancellation, Map.of("type", "token", "content", content));
            receivedContent = true;
          }

          JsonNode doneNode = chunk.get("done");

          if (doneNode != null && doneNode.isBoolean() && doneNode.booleanValue()) {
            if (!receivedContent) {
              throw new ProviderInferenceException(
                  "Ollama completed inference without returning assistant text.");
            }

            sendCompletedEvent(eventSink, cancellation, chunk, request.model());
            completed = true;
            break;
          }
        }
      } finally {
        cancellation.closeResponseBody();
      }

      if (cancellation.isTimedOut()) {
        sendErrorEvent(eventSink, cancellation, cancellation.timeoutCause());
        return;
      }

      if (cancellation.isCancelled()) {
        return;
      }

      if (!completed) {
        throw new ProviderInferenceException("Ollama ended the stream without a completion event.");
      }

    } catch (IOException exception) {
      if (cancellation.isTimedOut()) {
        sendErrorEvent(eventSink, cancellation, cancellation.timeoutCause());
        return;
      }

      cancellation.cancel();
      throw exception;

    } catch (RuntimeException exception) {
      if (cancellation.isCancelled()) {
        return;
      }

      if (cancellation.isTimedOut()) {
        sendErrorEvent(eventSink, cancellation, cancellation.timeoutCause());
        return;
      }

      sendErrorEvent(eventSink, cancellation, exception);

    } finally {
      cancellation.closeResponseBody();
    }
  }

  private HttpResponse<InputStream> awaitResponse(
      CompletableFuture<HttpResponse<InputStream>> future, StreamCancellation cancellation) {

    try {
      return future.get(headerTimeout.toMillis(), TimeUnit.MILLISECONDS);

    } catch (TimeoutException exception) {
      cancellation.timeout(new ProviderTimeoutException());
      throw cancellation.timeoutCause();

    } catch (InterruptedException exception) {
      cancellation.cancel();
      Thread.currentThread().interrupt();
      throw new ProviderUnavailableException("Streaming request was interrupted.");

    } catch (java.util.concurrent.CancellationException exception) {
      if (cancellation.isTimedOut()) {
        throw cancellation.timeoutCause();
      }

      throw new ProviderUnavailableException("Streaming request was cancelled.");

    } catch (ExecutionException exception) {
      if (cancellation.isTimedOut()) {
        throw cancellation.timeoutCause();
      }

      if (cancellation.isCancelled()) {
        throw new ProviderUnavailableException("Streaming request was cancelled.");
      }

      throw new ProviderUnavailableException("Unable to communicate with Ollama.");
    }
  }

  private HttpRequest buildRequest(ChatCompletionRequest request) {
    Map<String, Object> options = new LinkedHashMap<>();

    options.put("temperature", request.options().temperature());
    options.put("top_p", request.options().topP());
    options.put("top_k", request.options().topK());
    options.put("num_predict", request.options().numPredict());

    if (request.options().seed() != null) {
      options.put("seed", request.options().seed());
    }

    Map<String, Object> payload = new LinkedHashMap<>();
    payload.put("model", request.model());
    payload.put("messages", request.messages());
    payload.put("options", options);
    payload.put("think", false);
    payload.put("stream", true);

    return HttpRequest.newBuilder()
        .uri(URI.create(baseUrl + "/api/chat"))
        .timeout(totalTimeout)
        .header("Content-Type", "application/json")
        .header("Accept", "application/x-ndjson")
        .POST(HttpRequest.BodyPublishers.ofString(objectMapper.writeValueAsString(payload)))
        .build();
  }

  private RuntimeException providerExceptionForStatus(int status, String model) {
    if (status == 404) {
      throw new ModelNotFoundException(model);
    }

    if (status >= 500) {
      throw new ProviderUnavailableException("Ollama is currently unavailable. Please try again.");
    }

    return new ProviderInferenceException(
        "Ollama rejected the streaming request (HTTP " + status + ").");
  }

  private JsonNode parseChunk(String line) {
    try {
      JsonNode chunk = objectMapper.readTree(line);

      if (chunk == null || !chunk.isObject()) {
        throw new ProviderInferenceException("Ollama returned an invalid streaming response.");
      }

      return chunk;

    } catch (RuntimeException exception) {
      if (exception instanceof ProviderInferenceException) {
        throw exception;
      }

      throw new ProviderInferenceException("Ollama returned an invalid streaming response.");
    }
  }

  private String readBoundedLine(InputStream inputStream, StreamTimeoutGuard timeoutGuard)
      throws IOException {

    ByteArrayOutputStream buffer = new ByteArrayOutputStream();
    int value;

    while ((value = inputStream.read()) != -1) {
      timeoutGuard.recordActivity();

      if (value == '\n') {
        break;
      }

      if (buffer.size() >= MAX_LINE_BYTES) {
        throw new ProviderInferenceException(
            "Ollama returned a streaming event that exceeded the maximum permitted size.");
      }

      buffer.write(value);
    }

    if (value == -1 && buffer.size() == 0) {
      return null;
    }

    byte[] bytes = buffer.toByteArray();
    int length = bytes.length;

    if (length > 0 && bytes[length - 1] == '\r') {
      length--;
    }

    return new String(bytes, 0, length, StandardCharsets.UTF_8);
  }

  private void sendCompletedEvent(
      StreamEventSink eventSink,
      StreamCancellation cancellation,
      JsonNode chunk,
      String requestedModel)
      throws IOException {

    String model = optionalText(chunk, "model");

    Map<String, Object> event = new LinkedHashMap<>();
    event.put("type", "completed");
    event.put("model", model == null ? requestedModel : model);
    event.put("doneReason", optionalText(chunk, "done_reason"));
    event.put("totalDuration", optionalLong(chunk, "total_duration"));
    event.put("loadDuration", optionalLong(chunk, "load_duration"));
    event.put("promptEvalCount", optionalLong(chunk, "prompt_eval_count"));
    event.put("promptEvalDuration", optionalLong(chunk, "prompt_eval_duration"));
    event.put("evalCount", optionalLong(chunk, "eval_count"));
    event.put("evalDuration", optionalLong(chunk, "eval_duration"));

    sendEvent(eventSink, cancellation, event);
  }

  void sendErrorEvent(
      StreamEventSink eventSink, StreamCancellation cancellation, RuntimeException exception)
      throws IOException {

    String code;
    String message;

    if (exception instanceof ModelNotFoundException) {
      code = "MODEL_NOT_FOUND";
      message = exception.getMessage();
    } else if (exception instanceof ProviderTimeoutException) {
      code = "PROVIDER_TIMEOUT";
      message = exception.getMessage();
    } else if (exception instanceof ProviderUnavailableException) {
      code = "PROVIDER_UNAVAILABLE";
      message = exception.getMessage();
    } else if (exception instanceof ProviderInferenceException) {
      code = "PROVIDER_INFERENCE_FAILED";
      message = exception.getMessage();
    } else {
      code = "STREAM_FAILED";
      message = "The streaming request could not be completed.";
    }

    Map<String, Object> event = Map.of("type", "error", "code", code, "message", message);

    if (cancellation.isTimedOut()) {
      eventSink.send(event);
    } else {
      sendEvent(eventSink, cancellation, event);
    }
  }

  private void sendEvent(
      StreamEventSink eventSink, StreamCancellation cancellation, Map<String, Object> event)
      throws IOException {

    if (!cancellation.shouldStop()) {
      eventSink.send(event);
    }
  }

  private void closeBody(InputStream inputStream) {
    try {
      inputStream.close();
    } catch (IOException ignored) {
      // Best-effort cleanup.
    }
  }

  private String optionalText(JsonNode node, String field) {
    JsonNode value = node.get(field);

    if (value == null || value.isNull() || !value.isTextual()) {
      return null;
    }

    String text = value.asString();
    return text.isBlank() ? null : text;
  }

  private String optionalTextAllowEmpty(JsonNode node, String field) {
    JsonNode value = node.get(field);

    if (value == null || value.isNull() || !value.isTextual()) {
      return null;
    }

    return value.asString();
  }

  private Long optionalLong(JsonNode node, String field) {
    JsonNode value = node.get(field);

    if (value == null || !value.isIntegralNumber() || !value.canConvertToLong()) {
      return null;
    }

    return value.longValue();
  }
}
