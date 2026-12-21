package com.aifoundry.runtime.provider;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

class OllamaProviderTest {

  private static final String BASE_URL = "http://127.0.0.1:11434";

  @Test
  void shouldReturnConnectedStatus() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();

    server
        .expect(requestTo(BASE_URL + "/api/version"))
        .andExpect(method(HttpMethod.GET))
        .andRespond(
            withSuccess(
                """
                {"version":"0.15.0"}
                """,
                MediaType.APPLICATION_JSON));

    RestClient client = builder.build();
    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ProviderStatus status = provider.getStatus();

    assertThat(status.providerId()).isEqualTo("ollama");
    assertThat(status.status()).isEqualTo("connected");
    assertThat(status.version()).isEqualTo("0.15.0");

    server.verify();
  }

  @Test
  void shouldReturnNormalizedInstalledModels() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();

    server
        .expect(requestTo(BASE_URL + "/api/tags"))
        .andExpect(method(HttpMethod.GET))
        .andRespond(
            withSuccess(
                """
                {
                  "models": [
                    {
                      "name": "llama3.2:latest",
                      "model": "llama3.2:latest",
                      "size": 2019393189,
                      "digest": "sha256:example",
                      "modified_at": "2026-12-18T10:00:00Z",
                      "details": {
                        "format": "gguf",
                        "family": "llama",
                        "parameter_size": "3.2B",
                        "quantization_level": "Q4_K_M"
                      }
                    }
                  ]
                }
                """,
                MediaType.APPLICATION_JSON));

    RestClient client = builder.build();
    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ModelListResponse response = provider.listModels();

    assertThat(response.providerId()).isEqualTo("ollama");
    assertThat(response.models()).hasSize(1);

    ModelInfo model = response.models().getFirst();

    assertThat(model.name()).isEqualTo("llama3.2:latest");
    assertThat(model.size()).isEqualTo(2019393189L);
    assertThat(model.details().family()).isEqualTo("llama");
    assertThat(model.details().parameterSize()).isEqualTo("3.2B");
    assertThat(model.details().quantizationLevel()).isEqualTo("Q4_K_M");

    server.verify();
  }

  @Test
  void shouldReturnEmptyModelListWhenNoModelsAreInstalled() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();

    server
        .expect(requestTo(BASE_URL + "/api/tags"))
        .andRespond(
            withSuccess(
                """
                {"models":[]}
                """,
                MediaType.APPLICATION_JSON));

    RestClient client = builder.build();
    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ModelListResponse response = provider.listModels();

    assertThat(response.models()).isEmpty();

    server.verify();
  }

  @Test
  void shouldReportDisconnectedWhenOllamaCannotBeReached() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();

    server
        .expect(requestTo(BASE_URL + "/api/version"))
        .andRespond(
            org.springframework.test.web.client.response.MockRestResponseCreators
                .withServerError());

    RestClient client = builder.build();
    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ProviderStatus status = provider.getStatus();

    assertThat(status.status()).isEqualTo("disconnected");
    assertThat(status.version()).isNull();

    server.verify();
  }
}
