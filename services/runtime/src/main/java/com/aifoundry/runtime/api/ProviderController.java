package com.aifoundry.runtime.api;

import com.aifoundry.runtime.provider.ChatCompletionRequest;
import com.aifoundry.runtime.provider.ChatCompletionResponse;
import com.aifoundry.runtime.provider.ModelListResponse;
import com.aifoundry.runtime.provider.OllamaProvider;
import com.aifoundry.runtime.provider.OllamaStreamingService;
import com.aifoundry.runtime.provider.ProviderCatalogResponse;
import com.aifoundry.runtime.provider.ProviderDescriptor;
import com.aifoundry.runtime.provider.ProviderStatus;
import com.aifoundry.runtime.provider.StreamCancellation;
import java.io.IOException;
import java.util.List;
import java.util.concurrent.RejectedExecutionException;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.task.TaskExecutor;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.ResponseBodyEmitter;
import tools.jackson.databind.ObjectMapper;

@RestController
@RequestMapping("/api/v1/providers")
public class ProviderController {

  private static final MediaType NDJSON = MediaType.parseMediaType("application/x-ndjson");

  private static final long STREAM_TIMEOUT_MILLIS = 310_000L;

  private final OllamaProvider ollamaProvider;
  private final OllamaStreamingService ollamaStreamingService;
  private final TaskExecutor streamingExecutor;
  private final ObjectMapper objectMapper;
  private final String ollamaBaseUrl;
  private final StreamingShutdownCoordinator shutdownCoordinator;

  public ProviderController(
      OllamaProvider ollamaProvider,
      OllamaStreamingService ollamaStreamingService,
      @Qualifier("streamingExecutor") TaskExecutor streamingExecutor,
      ObjectMapper objectMapper,
      @Value("${foundry.providers.ollama.base-url}") String ollamaBaseUrl,
      StreamingShutdownCoordinator shutdownCoordinator) {

    this.ollamaProvider = ollamaProvider;
    this.ollamaStreamingService = ollamaStreamingService;
    this.streamingExecutor = streamingExecutor;
    this.objectMapper = objectMapper;
    this.ollamaBaseUrl = ollamaBaseUrl;
    this.shutdownCoordinator = shutdownCoordinator;
  }

  @GetMapping
  public ProviderCatalogResponse listProviders() {
    return new ProviderCatalogResponse(
        List.of(new ProviderDescriptor("ollama", "Ollama", "local", ollamaBaseUrl)));
  }

  @GetMapping("/ollama/health")
  public ProviderStatus ollamaHealth() {
    return ollamaProvider.getStatus();
  }

  @GetMapping("/ollama/models")
  public ModelListResponse ollamaModels() {
    return ollamaProvider.listModels();
  }

  @PostMapping(value = "/ollama/chat", consumes = MediaType.APPLICATION_JSON_VALUE)
  public ChatCompletionResponse chat(@RequestBody ChatCompletionRequest request) {
    return ollamaProvider.chat(request);
  }

  @PostMapping(
      value = "/ollama/chat/stream",
      consumes = MediaType.APPLICATION_JSON_VALUE,
      produces = "application/x-ndjson")
  public ResponseEntity<?> streamChat(@RequestBody ChatCompletionRequest request) {

    StreamCancellation cancellation = new StreamCancellation();

    if (!shutdownCoordinator.register(cancellation)) {
      return capacityExceededResponse();
    }

    ResponseBodyEmitter emitter = new ResponseBodyEmitter(STREAM_TIMEOUT_MILLIS);

    emitter.onCompletion(cancellation::cancel);
    emitter.onTimeout(cancellation::cancel);
    emitter.onError(exception -> cancellation.cancel());

    try {
      streamingExecutor.execute(() -> {
        try {
          if (cancellation.shouldStop()) {
            return;
          }

          ollamaStreamingService.stream(
              request,
              event -> {
                if (cancellation.isCancelled()) {
                  throw new IOException("Streaming client disconnected.");
                }

                String json = objectMapper.writeValueAsString(event);

                try {
                  emitter.send(json + "\n", NDJSON);
                } catch (IllegalStateException exception) {
                  throw new IOException("Streaming client disconnected.", exception);
                }
              },
              cancellation);

          if (!cancellation.isCancelled()) {
            cancellation.complete();
            emitter.complete();
          }

        } catch (IOException exception) {
          cancellation.cancel();

        } catch (RuntimeException exception) {
          cancellation.cancel();
          emitter.completeWithError(exception);

        } finally {
          shutdownCoordinator.unregister(cancellation);
        }
      });

    } catch (RejectedExecutionException exception) {
      cancellation.cancel();
      shutdownCoordinator.unregister(cancellation);
      return capacityExceededResponse();
    }

    return ResponseEntity.ok()
        .contentType(NDJSON)
        .cacheControl(CacheControl.noCache())
        .header("X-Content-Type-Options", "nosniff")
        .body(emitter);
  }

  private ResponseEntity<ApiErrorResponse> capacityExceededResponse() {
    return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
        .body(
            new ApiErrorResponse(
                "STREAM_CAPACITY_EXCEEDED",
                "Foundry is currently handling its maximum number of streaming requests. Please retry."));
  }
}
