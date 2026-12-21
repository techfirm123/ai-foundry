package com.aifoundry.runtime.provider;

import static org.assertj.core.api.Assertions.assertThat;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.*;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class OllamaStreamingServiceTest {

  private HttpServer server;
  private OllamaStreamingService streamingService;
  private ScheduledExecutorService timeoutScheduler;

  @BeforeEach
  void setUp() throws IOException {
    server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
    server.start();

    HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();

    timeoutScheduler = Executors.newScheduledThreadPool(2);

    streamingService =
        new OllamaStreamingService(
            client,
            timeoutScheduler,
            JsonMapper.builder().build(),
            "http://127.0.0.1:" + server.getAddress().getPort(),
            Duration.ofMillis(300),
            Duration.ofSeconds(3),
            Duration.ofMillis(500));
  }

  @AfterEach
  void tearDown() {
    if (server != null) {
      server.stop(0);
    }
    if (timeoutScheduler != null) {
      timeoutScheduler.shutdownNow();
    }
  }

  @Test
  void shouldStreamTokensAndCompletionMetrics() throws Exception {
    server.createContext(
        "/api/chat",
        exchange ->
            respond(
                exchange,
                200,
                """
                {"model":"test-model","message":{"role":"assistant","content":"Hello"},"done":false}
                {"model":"test-model","message":{"role":"assistant","content":" world"},"done":false}
                {"model":"test-model","message":{"role":"assistant","content":""},"done":true,"done_reason":"stop","total_duration":1000,"eval_count":2}
                """));

    List<Map<String, Object>> events = new ArrayList<>();

    streamingService.stream(request(), events::add, new StreamCancellation());

    assertThat(events).hasSize(4);
    assertThat(events.get(0).get("type")).isEqualTo("start");
    assertThat(events.get(1).get("type")).isEqualTo("token");
    assertThat(events.get(1).get("content")).isEqualTo("Hello");
    assertThat(events.get(2).get("type")).isEqualTo("token");
    assertThat(events.get(2).get("content")).isEqualTo(" world");
    assertThat(events.get(3).get("type")).isEqualTo("completed");
    assertThat(events.get(3).get("doneReason")).isEqualTo("stop");
    assertThat(events.get(3).get("evalCount")).isEqualTo(2L);
  }

  @Test
  void shouldStopDeliveringEventsWhenCancelledDuringStreaming() throws Exception {
    CountDownLatch firstChunkSent = new CountDownLatch(1);
    CountDownLatch allowSecondWrite = new CountDownLatch(1);

    server.createContext(
        "/api/chat",
        exchange -> {
          exchange.getResponseHeaders().add("Content-Type", "application/x-ndjson");
          exchange.sendResponseHeaders(200, 0);

          try (OutputStream output = exchange.getResponseBody()) {
            output.write(
                """
                {"model":"test-model","message":{"role":"assistant","content":"First"},"done":false}
                """
                    .getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.flush();

            firstChunkSent.countDown();

            try {
              allowSecondWrite.await(5, TimeUnit.SECONDS);

              output.write(
                  """
                  {"model":"test-model","message":{"role":"assistant","content":"Second"},"done":false}
                  """
                      .getBytes(java.nio.charset.StandardCharsets.UTF_8));
              output.flush();
            } catch (IOException ignored) {
              // The client may have closed the response stream.
            } catch (InterruptedException exception) {
              Thread.currentThread().interrupt();
            }
          }
        });

    StreamCancellation cancellation = new StreamCancellation();
    List<Map<String, Object>> events = new ArrayList<>();

    ExecutorService executor = Executors.newSingleThreadExecutor();

    try {
      CompletableFuture<Void> execution =
          CompletableFuture.runAsync(
              () -> {
                try {
                  streamingService.stream(
                      request(),
                      event -> {
                        events.add(event);

                        if ("token".equals(event.get("type"))) {
                          cancellation.cancel();
                        }
                      },
                      cancellation);
                } catch (IOException exception) {
                  throw new RuntimeException(exception);
                }
              },
              executor);

      assertThat(firstChunkSent.await(5, TimeUnit.SECONDS)).isTrue();

      execution.get(5, TimeUnit.SECONDS);

      assertThat(cancellation.isCancelled()).isTrue();
      assertThat(events).hasSize(2);
      assertThat(events.get(0).get("type")).isEqualTo("start");
      assertThat(events.get(1).get("type")).isEqualTo("token");
      assertThat(events.get(1).get("content")).isEqualTo("First");

    } finally {
      allowSecondWrite.countDown();
      executor.shutdownNow();
    }
  }

  @Test
  void shouldReportModelNotFound() throws Exception {
    server.createContext(
        "/api/chat", exchange -> respond(exchange, 404, "{\"error\":\"model not found\"}"));

    List<Map<String, Object>> events = new ArrayList<>();

    streamingService.stream(request(), events::add, new StreamCancellation());

    assertThat(events).hasSize(1);
    assertThat(events.getFirst().get("type")).isEqualTo("error");
    assertThat(events.getFirst().get("code")).isEqualTo("MODEL_NOT_FOUND");
  }

  @Test
  void shouldRejectOversizedStreamingLine() throws Exception {
    String oversizedLine = "x".repeat(1_048_577) + "\n";

    server.createContext("/api/chat", exchange -> respond(exchange, 200, oversizedLine));

    List<Map<String, Object>> events = new ArrayList<>();

    streamingService.stream(request(), events::add, new StreamCancellation());

    assertThat(events).hasSize(2);
    assertThat(events.get(0).get("type")).isEqualTo("start");
    assertThat(events.get(1).get("type")).isEqualTo("error");
    assertThat(events.get(1).get("code")).isEqualTo("PROVIDER_INFERENCE_FAILED");
  }

  @Test
  void shouldRejectInvalidNdjson() throws Exception {
    server.createContext("/api/chat", exchange -> respond(exchange, 200, "this-is-not-json\n"));

    List<Map<String, Object>> events = new ArrayList<>();

    streamingService.stream(request(), events::add, new StreamCancellation());

    assertThat(events).hasSize(2);
    assertThat(events.get(0).get("type")).isEqualTo("start");
    assertThat(events.get(1).get("type")).isEqualTo("error");
    assertThat(events.get(1).get("code")).isEqualTo("PROVIDER_INFERENCE_FAILED");
  }

  @Test
  void shouldTimeoutWhenStreamBecomesIdle() throws Exception {
    StreamCancellation cancellation = new StreamCancellation();

    try (StreamTimeoutGuard guard =
        new StreamTimeoutGuard(
            timeoutScheduler, cancellation, Duration.ofSeconds(5), Duration.ofMillis(200))) {

      Thread.sleep(500);

      assertThat(cancellation.isTimedOut()).isTrue();
      assertThat(cancellation.timeoutCause()).isInstanceOf(ProviderTimeoutException.class);
    }
  }

  @Test
  void shouldTimeoutWhenTotalDurationIsExceeded() throws Exception {
    StreamCancellation cancellation = new StreamCancellation();

    try (StreamTimeoutGuard guard =
        new StreamTimeoutGuard(
            timeoutScheduler, cancellation, Duration.ofMillis(200), Duration.ofSeconds(5))) {

      Thread.sleep(500);

      assertThat(cancellation.isTimedOut()).isTrue();
      assertThat(cancellation.timeoutCause()).isInstanceOf(ProviderTimeoutException.class);
    }
  }

  @Test
  void shouldNotTimeoutWhileStreamIsActive() throws Exception {
    StreamCancellation cancellation = new StreamCancellation();

    try (StreamTimeoutGuard guard =
        new StreamTimeoutGuard(
            timeoutScheduler, cancellation, Duration.ofSeconds(3), Duration.ofMillis(500))) {

      Thread.sleep(100);
      guard.recordActivity();

      Thread.sleep(100);
      guard.recordActivity();

      assertThat(cancellation.isTimedOut()).isFalse();
    }
  }

  @Test
  void shouldDeliverTimeoutErrorAfterCancellationStateChanges() throws Exception {
    StreamCancellation cancellation = new StreamCancellation();
    List<Map<String, Object>> events = new ArrayList<>();

    cancellation.timeout(new ProviderTimeoutException());

    streamingService.sendErrorEvent(events::add, cancellation, cancellation.timeoutCause());

    assertThat(events).hasSize(1);
    assertThat(events.getFirst().get("type")).isEqualTo("error");
    assertThat(events.getFirst().get("code")).isEqualTo("PROVIDER_TIMEOUT");
  }

  @Test
  void shouldReportTimeoutWhenResponseHeadersAreDelayed() throws Exception {
    CountDownLatch requestReceived = new CountDownLatch(1);

    server.createContext(
        "/api/chat",
        exchange -> {
          requestReceived.countDown();

          try {
            Thread.sleep(1_000);
            respond(exchange, 200, "");
          } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
          } catch (IOException ignored) {
            // The client may have cancelled the request after its timeout.
          }
        });

    List<Map<String, Object>> events = new ArrayList<>();
    StreamCancellation cancellation = new StreamCancellation();

    streamingService.stream(request(), events::add, cancellation);

    assertThat(requestReceived.await(1, TimeUnit.SECONDS)).isTrue();
    assertThat(cancellation.isTimedOut()).isTrue();
    assertThat(events).hasSize(1);
    assertThat(events.getFirst().get("type")).isEqualTo("error");
    assertThat(events.getFirst().get("code")).isEqualTo("PROVIDER_TIMEOUT");
  }

  @Test
  void shouldReportTimeoutWhenResponseBodyBecomesIdle() throws Exception {
    CountDownLatch firstChunkSent = new CountDownLatch(1);

    server.createContext(
        "/api/chat",
        exchange -> {
          exchange.getResponseHeaders().add("Content-Type", "application/x-ndjson");
          exchange.sendResponseHeaders(200, 0);

          try (OutputStream output = exchange.getResponseBody()) {
            output.write(
                """
                {"model":"test-model","message":{"role":"assistant","content":"First"},"done":false}
                """
                    .getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.flush();
            firstChunkSent.countDown();

            try {
              Thread.sleep(2_000);
            } catch (InterruptedException exception) {
              Thread.currentThread().interrupt();
            }
          } catch (IOException ignored) {
            // Expected when the client closes the response after its idle timeout.
          }
        });

    List<Map<String, Object>> events = new ArrayList<>();
    StreamCancellation cancellation = new StreamCancellation();

    streamingService.stream(request(), events::add, cancellation);

    assertThat(firstChunkSent.await(1, TimeUnit.SECONDS)).isTrue();
    assertThat(cancellation.isTimedOut()).isTrue();
    assertThat(events).hasSize(3);
    assertThat(events.get(0).get("type")).isEqualTo("start");
    assertThat(events.get(1).get("type")).isEqualTo("token");
    assertThat(events.get(2).get("type")).isEqualTo("error");
    assertThat(events.get(2).get("code")).isEqualTo("PROVIDER_TIMEOUT");
  }

  @Test
  void shouldNotTimeoutWhenTokensContinueArriving() throws Exception {
    server.createContext(
        "/api/chat",
        exchange -> {
          exchange.getResponseHeaders().add("Content-Type", "application/x-ndjson");
          exchange.sendResponseHeaders(200, 0);

          try (OutputStream output = exchange.getResponseBody()) {
            for (int index = 0; index < 4; index++) {
              String chunk =
                  """
                  {"model":"test-model","message":{"role":"assistant","content":"Token"},"done":false}
                  """;

              output.write(chunk.getBytes(java.nio.charset.StandardCharsets.UTF_8));
              output.flush();

              Thread.sleep(150);
            }

            output.write(
                """
                {"model":"test-model","message":{"role":"assistant","content":""},"done":true,"done_reason":"stop","eval_count":4}
                """
                    .getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.flush();

          } catch (IOException ignored) {
            // The client may have disconnected.
          } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
          }
        });

    List<Map<String, Object>> events = new ArrayList<>();
    StreamCancellation cancellation = new StreamCancellation();

    streamingService.stream(request(), events::add, cancellation);

    assertThat(cancellation.isTimedOut()).isFalse();
    assertThat(events).hasSize(6);
    assertThat(events.getFirst().get("type")).isEqualTo("start");
    assertThat(events.getLast().get("type")).isEqualTo("completed");
    assertThat(events.stream().filter(event -> "token".equals(event.get("type")))).hasSize(4);
  }

  private ChatCompletionRequest request() {
    return new ChatCompletionRequest(
        "test-model", List.of(new ChatMessage("user", "Hello")), GenerationOptions.defaults());
  }

  private void respond(HttpExchange exchange, int status, String body) throws IOException {
    byte[] bytes = body.getBytes(java.nio.charset.StandardCharsets.UTF_8);

    exchange.getResponseHeaders().add("Content-Type", "application/x-ndjson");
    exchange.sendResponseHeaders(status, bytes.length);

    try (OutputStream output = exchange.getResponseBody()) {
      output.write(bytes);
      output.flush();
    }
  }
}
