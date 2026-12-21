package com.aifoundry.runtime.provider;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class GenerationOptionsTest {

  private final JsonMapper objectMapper = JsonMapper.builder().build();

  @Test
  void shouldApplyDefaultsWhenOptionsAreExplicitlyNull() throws Exception {

    GenerationOptions options =
        objectMapper.readValue(
            """
            {
              "temperature": null,
              "topP": null,
              "topK": null,
              "seed": null,
              "numPredict": null
            }
            """,
            GenerationOptions.class);

    assertDefaults(options);
  }

  @Test
  void shouldApplyDefaultsWhenOptionsAreOmitted() throws Exception {

    GenerationOptions options = objectMapper.readValue("{}", GenerationOptions.class);

    assertDefaults(options);
  }

  @Test
  void shouldPreserveValidExplicitValues() throws Exception {

    GenerationOptions options =
        objectMapper.readValue(
            """
            {
              "temperature": 0.4,
              "topP": 0.8,
              "topK": 50,
              "seed": 42,
              "numPredict": 2048
            }
            """,
            GenerationOptions.class);

    assertThat(options.temperature()).isEqualTo(0.4);
    assertThat(options.topP()).isEqualTo(0.8);
    assertThat(options.topK()).isEqualTo(50);
    assertThat(options.seed()).isEqualTo(42);
    assertThat(options.numPredict()).isEqualTo(2048);
  }

  @Test
  void shouldRejectInvalidExplicitValues() {

    assertThatThrownBy(() -> new GenerationOptions(2.1, 0.9, 40, null, 512))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("Temperature");

    assertThatThrownBy(() -> new GenerationOptions(0.7, 0.0, 40, null, 512))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("Top-p");

    assertThatThrownBy(() -> new GenerationOptions(0.7, 0.9, 1001, null, 512))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("Top-k");

    assertThatThrownBy(() -> new GenerationOptions(0.7, 0.9, 40, -1, 512))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("Seed");

    assertThatThrownBy(() -> new GenerationOptions(0.7, 0.9, 40, null, 32769))
        .isInstanceOf(IllegalArgumentException.class)
        .hasMessageContaining("Maximum output tokens");
  }

  private void assertDefaults(GenerationOptions options) {
    assertThat(options.temperature()).isEqualTo(0.7);
    assertThat(options.topP()).isEqualTo(0.9);
    assertThat(options.topK()).isEqualTo(40);
    assertThat(options.seed()).isNull();
    assertThat(options.numPredict()).isEqualTo(512);
  }
}
