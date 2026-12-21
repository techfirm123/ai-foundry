package com.aifoundry.runtime.provider;

import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeoutException;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import tools.jackson.databind.JsonNode;

@Component
public class OllamaProvider {

  private static final String PROVIDER_ID = "ollama";
  private static final String DISPLAY_NAME = "Ollama";

  private final RestClient restClient;
  private final RestClient inferenceRestClient;
  private final String baseUrl;

  public OllamaProvider(
      @org.springframework.beans.factory.annotation.Qualifier("ollamaRestClient")
          RestClient ollamaRestClient,
      @org.springframework.beans.factory.annotation.Qualifier("ollamaInferenceRestClient")
          RestClient ollamaInferenceRestClient,
      @org.springframework.beans.factory.annotation.Value("${foundry.providers.ollama.base-url}")
          String baseUrl) {
    this.restClient = ollamaRestClient;
    this.inferenceRestClient = ollamaInferenceRestClient;
    this.baseUrl = baseUrl.replaceAll("/+$", "");
  }

  public ProviderStatus getStatus() {
    try {
      JsonNode response = getJson("/api/version");
      String version = optionalText(response, "version");

      return new ProviderStatus(
          PROVIDER_ID, DISPLAY_NAME, "connected", baseUrl, version, "Ollama is available.");

    } catch (ProviderUnavailableException exception) {
      return new ProviderStatus(
          PROVIDER_ID, DISPLAY_NAME, "disconnected", baseUrl, null, exception.getMessage());
    }
  }

  public ModelListResponse listModels() {
    JsonNode response = getJson("/api/tags");
    JsonNode rawModels = response.path("models");

    if (!rawModels.isArray()) {
      throw new ProviderUnavailableException("Ollama returned an invalid model catalogue.");
    }

    List<ModelInfo> models = new ArrayList<>();

    for (JsonNode rawModel : rawModels) {
      if (!rawModel.isObject()) {
        continue;
      }

      String name = optionalText(rawModel, "name");

      if (name == null) {
        name = optionalText(rawModel, "model");
      }

      if (name == null) {
        continue;
      }

      String model = optionalText(rawModel, "model");

      if (model == null) {
        model = name;
      }

      Long size = optionalLong(rawModel, "size");

      JsonNode rawDetails = rawModel.path("details");
      ModelDetails details = null;

      if (rawDetails.isObject()) {
        details =
            new ModelDetails(
                optionalText(rawDetails, "format"),
                optionalText(rawDetails, "family"),
                optionalText(rawDetails, "parameter_size"),
                optionalText(rawDetails, "quantization_level"));
      }

      models.add(
          new ModelInfo(
              name,
              model,
              size,
              optionalText(rawModel, "digest"),
              optionalText(rawModel, "modified_at"),
              details));
    }

    return new ModelListResponse(PROVIDER_ID, List.copyOf(models));
  }

  public ChatCompletionResponse chat(ChatCompletionRequest request) {
    Map<String, Object> payload = buildChatPayload(request);

    try {
      JsonNode response =
          inferenceRestClient.post().uri("/api/chat").body(payload).retrieve().body(JsonNode.class);

      return normalizeChatResponse(response, request.model());

    } catch (RestClientResponseException exception) {
      HttpStatusCode status = exception.getStatusCode();

      if (status.value() == 404) {
        throw new ModelNotFoundException(request.model());
      }

      if (status.is5xxServerError()) {
        throw new ProviderUnavailableException(
            "Ollama is currently unavailable. Please try again.");
      }

      throw new ProviderInferenceException(
          "Ollama rejected the inference request (HTTP " + status.value() + ").");

    } catch (ResourceAccessException exception) {
      if (isTimeout(exception)) {
        throw new ProviderTimeoutException();
      }

      throw new ProviderUnavailableException("Unable to communicate with Ollama.");

    } catch (RestClientException exception) {
      if (isTimeout(exception)) {
        throw new ProviderTimeoutException();
      }

      throw new ProviderInferenceException("Ollama returned an invalid inference response.");
    }
  }

  private Map<String, Object> buildChatPayload(ChatCompletionRequest request) {
    GenerationOptions options = request.options();

    Map<String, Object> providerOptions = new LinkedHashMap<>();
    providerOptions.put("temperature", options.temperature());
    providerOptions.put("top_p", options.topP());
    providerOptions.put("top_k", options.topK());
    providerOptions.put("num_predict", options.numPredict());

    if (options.seed() != null) {
      providerOptions.put("seed", options.seed());
    }

    Map<String, Object> payload = new LinkedHashMap<>();
    payload.put("model", request.model());
    payload.put("messages", request.messages());
    payload.put("options", providerOptions);
    payload.put("think", false);
    payload.put("stream", false);

    return payload;
  }

  private ChatCompletionResponse normalizeChatResponse(JsonNode response, String requestedModel) {

    if (response == null || !response.isObject()) {
      throw new ProviderInferenceException(
          "Ollama returned an empty or invalid inference response.");
    }

    String providerError = optionalText(response, "error");

    if (providerError != null) {
      throw new ProviderInferenceException("Ollama could not complete the inference request.");
    }

    JsonNode message = response.path("message");

    String role = optionalText(message, "role");
    String content = optionalTextAllowEmpty(message, "content");

    if (!"assistant".equals(role) || content == null || content.isBlank()) {
      throw new ProviderInferenceException(
          "Ollama completed inference without returning assistant text.");
    }

    JsonNode doneNode = response.get("done");

    if (doneNode == null || !doneNode.isBoolean() || !doneNode.booleanValue()) {
      throw new ProviderInferenceException("Ollama returned an incomplete inference response.");
    }

    String model = optionalText(response, "model");

    if (model == null) {
      model = requestedModel;
    }

    return new ChatCompletionResponse(
        model,
        optionalText(response, "created_at"),
        new ChatResponseMessage(role, content),
        true,
        optionalText(response, "done_reason"),
        optionalLong(response, "total_duration"),
        optionalLong(response, "load_duration"),
        optionalLong(response, "prompt_eval_count"),
        optionalLong(response, "prompt_eval_duration"),
        optionalLong(response, "eval_count"),
        optionalLong(response, "eval_duration"));
  }

  private JsonNode getJson(String path) {
    try {
      JsonNode response = restClient.get().uri(path).retrieve().body(JsonNode.class);

      if (response == null || !response.isObject()) {
        throw new ProviderUnavailableException("Ollama returned an invalid response.");
      }

      return response;

    } catch (RestClientException exception) {
      throw new ProviderUnavailableException(
          "Unable to communicate with Ollama. Check that Ollama is running and accessible.");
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

  private boolean isTimeout(Throwable exception) {
    Throwable current = exception;

    while (current != null) {
      if (current instanceof SocketTimeoutException
          || current instanceof HttpTimeoutException
          || current instanceof TimeoutException) {
        return true;
      }

      current = current.getCause();
    }

    return false;
  }
}
