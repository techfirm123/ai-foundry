use serde::{Deserialize, Serialize};

use crate::core_runtime::CoreRuntime;

/// Connectivity information for an inference provider.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ProviderStatus {
    pub provider_id: String,
    pub display_name: String,
    pub status: String,
    pub base_url: String,
    pub version: Option<String>,
    pub message: String,
}

/// Normalized model metadata.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ModelDetails {
    pub format: Option<String>,
    pub family: Option<String>,
    pub parameter_size: Option<String>,
    pub quantization_level: Option<String>,
}

/// Provider-neutral installed model representation.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ModelInfo {
    pub name: String,
    pub model: String,
    pub size: Option<u64>,
    pub digest: Option<String>,
    pub modified_at: Option<String>,
    pub details: Option<ModelDetails>,
}

/// Installed models returned by a provider.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ModelListResponse {
    pub provider_id: String,
    pub models: Vec<ModelInfo>,
}

/// Supported chat message roles.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum ChatRole {
    System,
    User,
    Assistant,
}

/// A normalized chat message.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub struct ChatMessage {
    pub role: ChatRole,
    pub content: String,
}

/// Generation parameters sent to the inference provider.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub struct GenerationOptions {
    pub temperature: f64,
    pub top_p: f64,
    pub top_k: u32,
    pub seed: Option<u64>,
    pub num_predict: u32,
}

impl Default for GenerationOptions {
    fn default() -> Self {
        Self {
            temperature: 0.7,
            top_p: 0.9,
            top_k: 40,
            seed: None,
            num_predict: 512,
        }
    }
}

/// Provider-neutral chat completion request.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ChatCompletionRequest {
    pub model: String,
    pub messages: Vec<ChatMessage>,
    #[serde(default)]
    pub options: GenerationOptions,
}

/// Normalized chat completion response.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ChatCompletionResponse {
    pub model: String,
    pub created_at: String,
    pub message: ChatMessage,
    pub done: bool,
    pub done_reason: Option<String>,
    pub total_duration: Option<u64>,
    pub load_duration: Option<u64>,
    pub prompt_eval_count: Option<u64>,
    pub prompt_eval_duration: Option<u64>,
    pub eval_count: Option<u64>,
    pub eval_duration: Option<u64>,
}

/// Retrieves and deserializes Ollama provider status.
pub fn get_ollama_status(runtime: &CoreRuntime) -> Result<ProviderStatus, String> {
    let response = runtime.get_ollama_provider_status_json()?;

    serde_json::from_value(response)
        .map_err(|error| format!("Invalid Ollama provider status response: {error}"))
}

/// Retrieves installed Ollama models.
pub fn list_ollama_models(runtime: &CoreRuntime) -> Result<ModelListResponse, String> {
    let response = runtime.list_ollama_models_json()?;

    serde_json::from_value(response)
        .map_err(|error| format!("Invalid Ollama model catalogue response: {error}"))
}

/// Sends a chat completion request through the private Rust-to-Core bridge.
pub async fn chat_with_ollama(
    runtime: &CoreRuntime,
    request: ChatCompletionRequest,
) -> Result<ChatCompletionResponse, String> {
    let response = crate::core_runtime::inference::chat(runtime, &request).await?;

    serde_json::from_value(response)
        .map_err(|error| format!("Invalid Ollama chat completion response: {error}"))
}

#[cfg(test)]
mod tests {
    use super::{
        ChatCompletionRequest, ChatCompletionResponse, ChatMessage, ChatRole, GenerationOptions,
        ModelListResponse, ProviderStatus,
    };

    #[test]
    fn deserializes_connected_provider_status() {
        let payload = serde_json::json!({
            "provider_id": "ollama",
            "display_name": "Ollama",
            "status": "connected",
            "base_url": "http://127.0.0.1:11434",
            "version": "0.6.0",
            "message": "Ollama is available."
        });

        let result: ProviderStatus =
            serde_json::from_value(payload).expect("status should deserialize");

        assert_eq!(result.provider_id, "ollama");
        assert_eq!(result.status, "connected");
        assert_eq!(result.version.as_deref(), Some("0.6.0"));
    }

    #[test]
    fn deserializes_disconnected_provider_status() {
        let payload = serde_json::json!({
            "provider_id": "ollama",
            "display_name": "Ollama",
            "status": "disconnected",
            "base_url": "http://127.0.0.1:11434",
            "version": null,
            "message": "Ollama is unavailable."
        });

        let result: ProviderStatus =
            serde_json::from_value(payload).expect("status should deserialize");

        assert_eq!(result.status, "disconnected");
        assert_eq!(result.version, None);
    }

    #[test]
    fn deserializes_model_catalogue_with_optional_metadata() {
        let payload = serde_json::json!({
            "provider_id": "ollama",
            "models": [
                {
                    "name": "llama3.2:latest",
                    "model": "llama3.2:latest",
                    "size": 2000000000_u64,
                    "digest": "abc123",
                    "modified_at": "2026-12-16T10:00:00Z",
                    "details": {
                        "format": "gguf",
                        "family": "llama",
                        "parameter_size": "3B",
                        "quantization_level": "Q4_K_M"
                    }
                },
                {
                    "name": "custom-model",
                    "model": "custom-model",
                    "size": null,
                    "digest": null,
                    "modified_at": null,
                    "details": null
                }
            ]
        });

        let result: ModelListResponse =
            serde_json::from_value(payload).expect("catalogue should deserialize");

        assert_eq!(result.provider_id, "ollama");
        assert_eq!(result.models.len(), 2);
        assert_eq!(
            result.models[0]
                .details
                .as_ref()
                .and_then(|details| details.parameter_size.as_deref()),
            Some("3B")
        );
        assert!(result.models[1].details.is_none());
    }

    #[test]
    fn deserializes_empty_model_catalogue() {
        let payload = serde_json::json!({
            "provider_id": "ollama",
            "models": []
        });

        let result: ModelListResponse =
            serde_json::from_value(payload).expect("catalogue should deserialize");

        assert!(result.models.is_empty());
    }

    #[test]
    fn serializes_chat_request_using_core_api_contract() {
        let request = ChatCompletionRequest {
            model: "llama3.2:latest".to_string(),
            messages: vec![
                ChatMessage {
                    role: ChatRole::System,
                    content: "You are a helpful assistant.".to_string(),
                },
                ChatMessage {
                    role: ChatRole::User,
                    content: "Explain Rust ownership.".to_string(),
                },
            ],
            options: GenerationOptions::default(),
        };

        let payload = serde_json::to_value(request).expect("chat request should serialize");

        assert_eq!(payload["model"], "llama3.2:latest");
        assert_eq!(payload["messages"][0]["role"], "system");
        assert_eq!(payload["messages"][1]["role"], "user");
        assert_eq!(payload["options"]["temperature"], 0.7);
        assert_eq!(payload["options"]["top_p"], 0.9);
        assert_eq!(payload["options"]["top_k"], 40);
        assert_eq!(payload["options"]["num_predict"], 512);
    }

    #[test]
    fn deserializes_chat_completion_response() {
        let payload = serde_json::json!({
            "model": "llama3.2:latest",
            "created_at": "2026-12-16T10:00:00Z",
            "message": {
                "role": "assistant",
                "content": "Rust uses ownership to manage memory safely."
            },
            "done": true,
            "done_reason": "stop",
            "total_duration": 1200000000_u64,
            "load_duration": 100000000_u64,
            "prompt_eval_count": 15,
            "prompt_eval_duration": 200000000_u64,
            "eval_count": 12,
            "eval_duration": 900000000_u64
        });

        let result: ChatCompletionResponse =
            serde_json::from_value(payload).expect("chat response should deserialize");

        assert_eq!(result.model, "llama3.2:latest");
        assert_eq!(result.message.role, ChatRole::Assistant);
        assert_eq!(
            result.message.content,
            "Rust uses ownership to manage memory safely."
        );
        assert!(result.done);
        assert_eq!(result.done_reason.as_deref(), Some("stop"));
        assert_eq!(result.eval_count, Some(12));
    }

    #[test]
    fn generation_options_have_expected_defaults() {
        let options = GenerationOptions::default();

        assert_eq!(options.temperature, 0.7);
        assert_eq!(options.top_p, 0.9);
        assert_eq!(options.top_k, 40);
        assert_eq!(options.seed, None);
        assert_eq!(options.num_predict, 512);
    }

    #[test]
    fn chat_request_defaults_options_when_omitted() {
        let payload = serde_json::json!({
            "model": "llama3.2:latest",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello"
                }
            ]
        });

        let result: ChatCompletionRequest =
            serde_json::from_value(payload).expect("chat request should deserialize");

        assert_eq!(result.options, GenerationOptions::default());
    }
}
