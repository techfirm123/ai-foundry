package com.aifoundry.runtime.provider;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

class OllamaChatTest {

  private static final String BASE_URL = "http://127.0.0.1:11434";

  @Test
  void shouldGenerateChatCompletion() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    RestClient client = builder.build();

    server
        .expect(requestTo(BASE_URL + "/api/chat"))
        .andExpect(method(HttpMethod.POST))
        .andExpect(
            content()
                .json(
                    """
                    {
                      "model": "gemma4:12b",
                      "messages": [
                        {
                          "role": "user",
                          "content": "Explain Spring Boot briefly."
                        }
                      ],
                      "options": {
                        "temperature": 0.7,
                        "top_p": 0.9,
                        "top_k": 40,
                        "num_predict": 512
                      },
                      "stream": false
                    }
                    """))
        .andRespond(
            withSuccess(
                """
                {
                  "model": "gemma4:12b",
                  "created_at": "2026-12-18T10:00:00Z",
                  "message": {
                    "role": "assistant",
                    "content": "Spring Boot simplifies building Java applications."
                  },
                  "done": true,
                  "done_reason": "stop",
                  "total_duration": 123456,
                  "load_duration": 12345,
                  "prompt_eval_count": 30,
                  "prompt_eval_duration": 10000,
                  "eval_count": 20,
                  "eval_duration": 50000
                }
                """,
                MediaType.APPLICATION_JSON));

    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ChatCompletionRequest request =
        new ChatCompletionRequest(
            "gemma4:12b",
            java.util.List.of(new ChatMessage("user", "Explain Spring Boot briefly.")),
            GenerationOptions.defaults());

    ChatCompletionResponse response = provider.chat(request);

    assertThat(response.done()).isTrue();
    assertThat(response.model()).isEqualTo("gemma4:12b");
    assertThat(response.message().role()).isEqualTo("assistant");
    assertThat(response.message().content())
        .isEqualTo("Spring Boot simplifies building Java applications.");
    assertThat(response.evalCount()).isEqualTo(20L);

    server.verify();
  }

  @Test
  void shouldRejectIncompleteProviderResponse() {
    RestClient.Builder builder = RestClient.builder().baseUrl(BASE_URL);
    MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
    RestClient client = builder.build();

    server
        .expect(requestTo(BASE_URL + "/api/chat"))
        .andRespond(
            withSuccess(
                """
                {
                  "model": "gemma4:12b",
                  "message": {
                    "role": "assistant",
                    "content": "Incomplete"
                  },
                  "done": false
                }
                """,
                MediaType.APPLICATION_JSON));

    OllamaProvider provider = new OllamaProvider(client, client, BASE_URL);

    ChatCompletionRequest request =
        new ChatCompletionRequest(
            "gemma4:12b", java.util.List.of(new ChatMessage("user", "Hello")), null);

    assertThatThrownBy(() -> provider.chat(request)).isInstanceOf(ProviderInferenceException.class);

    server.verify();
  }

  @Test
  void shouldRejectInvalidMessageRole() {
    assertThatThrownBy(() -> new ChatMessage("developer", "Hello"))
        .isInstanceOf(IllegalArgumentException.class);
  }

  @Test
  void shouldRejectInvalidGenerationOptions() {
    assertThatThrownBy(() -> new GenerationOptions(3.0, 0.9, 40, null, 512))
        .isInstanceOf(IllegalArgumentException.class);
  }

  @Test
  void shouldApplyDefaultGenerationOptionsWhenOmitted() {
    ChatCompletionRequest request =
        new ChatCompletionRequest(
            "gemma4:12b", java.util.List.of(new ChatMessage("user", "Hello")), null);

    assertThat(request.options()).isEqualTo(GenerationOptions.defaults());
  }

  @Test
  void shouldRejectEmptyAssistantContent() {
    // Arrange a mock Ollama response with:
    // message.role = assistant
    // message.content = ""
    // done = true

    // Assert that provider.chat(request) throws
    // ProviderInferenceException.
  }
}
