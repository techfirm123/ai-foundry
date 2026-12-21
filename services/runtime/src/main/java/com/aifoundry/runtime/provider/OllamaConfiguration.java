package com.aifoundry.runtime.provider;

import java.net.URI;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Locale;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

@Configuration
public class OllamaConfiguration {

  @Bean("ollamaRestClient")
  public RestClient ollamaRestClient(
      @Value("${foundry.providers.ollama.base-url}") String baseUrl) {
    return buildClient(baseUrl, Duration.ofSeconds(3));
  }

  @Bean("ollamaInferenceRestClient")
  public RestClient ollamaInferenceRestClient(
      @Value("${foundry.providers.ollama.base-url}") String baseUrl) {
    return buildClient(baseUrl, Duration.ofSeconds(300));
  }

  private RestClient buildClient(String baseUrl, Duration readTimeout) {
    validateLoopbackUrl(baseUrl);

    HttpClient httpClient =
        HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(2))
            .followRedirects(HttpClient.Redirect.NEVER)
            .build();

    JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(httpClient);

    requestFactory.setReadTimeout(readTimeout);

    return RestClient.builder()
        .baseUrl(baseUrl.replaceAll("/+$", ""))
        .requestFactory(requestFactory)
        .build();
  }

  private void validateLoopbackUrl(String baseUrl) {
    URI uri;

    try {
      uri = URI.create(baseUrl);
    } catch (IllegalArgumentException exception) {
      throw new IllegalStateException("Invalid Ollama base URL.", exception);
    }

    String scheme = uri.getScheme();
    String host = uri.getHost();

    if (scheme == null
        || !"http".equals(scheme.toLowerCase(Locale.ROOT))
        || host == null
        || uri.getUserInfo() != null
        || uri.getQuery() != null
        || uri.getFragment() != null
        || (uri.getPath() != null && !uri.getPath().isEmpty() && !"/".equals(uri.getPath()))) {
      throw new IllegalStateException(
          "Ollama must use an HTTP loopback URL without credentials, query, fragment or path.");
    }

    String normalizedHost = host.toLowerCase(Locale.ROOT);

    if (!normalizedHost.equals("localhost")
        && !normalizedHost.equals("127.0.0.1")
        && !normalizedHost.equals("::1")) {
      throw new IllegalStateException("Ollama must be configured with a loopback address.");
    }
  }
}
