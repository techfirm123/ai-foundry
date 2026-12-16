use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::Value;
use tauri::ipc::Channel;
use tokio_util::sync::CancellationToken;

use crate::core_api::ChatCompletionRequest;
use crate::core_runtime::CoreRuntime;

const CORE_API_BASE_URL: &str = "http://127.0.0.1:8765";
const INFERENCE_TIMEOUT: Duration = Duration::from_secs(310);
const CONNECT_TIMEOUT: Duration = Duration::from_secs(2);
const MAX_NDJSON_LINE_BYTES: usize = 1024 * 1024;

/// A normalized event relayed from Foundry Core to the desktop frontend.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct ChatStreamEvent {
    pub event: String,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub content: Option<String>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub done_reason: Option<String>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub total_duration: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub load_duration: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub prompt_eval_count: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub prompt_eval_duration: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub eval_count: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub eval_duration: Option<u64>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

impl ChatStreamEvent {
    fn error(message: impl Into<String>) -> Self {
        Self {
            event: "error".to_string(),
            content: None,
            model: None,
            done_reason: None,
            total_duration: None,
            load_duration: None,
            prompt_eval_count: None,
            prompt_eval_duration: None,
            eval_count: None,
            eval_duration: None,
            error: Some(message.into()),
        }
    }

    fn cancelled() -> Self {
        Self {
            event: "cancelled".to_string(),
            content: None,
            model: None,
            done_reason: None,
            total_duration: None,
            load_duration: None,
            prompt_eval_count: None,
            prompt_eval_duration: None,
            eval_count: None,
            eval_duration: None,
            error: None,
        }
    }
}

/// Tracks active streaming requests and their cancellation tokens.
///
/// Clones share the same active-request registry.
#[derive(Clone, Default)]
pub struct StreamingManager {
    active: Arc<Mutex<HashMap<String, CancellationToken>>>,
}

impl StreamingManager {
    fn register(&self, stream_id: &str) -> Result<CancellationToken, String> {
        if stream_id.is_empty()
            || stream_id.len() > 128
            || !stream_id
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')
        {
            return Err("Invalid inference stream identifier.".to_string());
        }

        let mut active = self
            .active
            .lock()
            .map_err(|_| "Inference stream registry lock is poisoned.".to_string())?;

        if active.contains_key(stream_id) {
            return Err("An inference stream with this identifier already exists.".to_string());
        }

        let cancellation = CancellationToken::new();
        active.insert(stream_id.to_string(), cancellation.clone());

        Ok(cancellation)
    }

    /// Requests cancellation of one active stream.
    ///
    /// Returns false when the stream has already finished or is unknown.
    pub fn cancel(&self, stream_id: &str) -> Result<bool, String> {
        let active = self
            .active
            .lock()
            .map_err(|_| "Inference stream registry lock is poisoned.".to_string())?;

        let Some(cancellation) = active.get(stream_id) else {
            return Ok(false);
        };

        cancellation.cancel();

        Ok(true)
    }

    fn finish(&self, stream_id: &str) {
        if let Ok(mut active) = self.active.lock() {
            active.remove(stream_id);
        }
    }

    /// Requests cancellation of all active streams during application exit.
    pub fn cancel_all(&self) -> Result<(), String> {
        let active = self
            .active
            .lock()
            .map_err(|_| "Inference stream registry lock is poisoned.".to_string())?;

        for cancellation in active.values() {
            cancellation.cancel();
        }

        Ok(())
    }
}

/// Starts an inference stream without blocking the Tauri command.
pub(crate) fn start_stream(
    runtime: &CoreRuntime,
    manager: StreamingManager,
    stream_id: String,
    request: ChatCompletionRequest,
    channel: Channel<ChatStreamEvent>,
) -> Result<(), String> {
    let cancellation = manager.register(&stream_id)?;
    let runtime_token = runtime.token.clone();

    let task_manager = manager.clone();
    let task_stream_id = stream_id;
    let error_channel = channel.clone();

    tauri::async_runtime::spawn(async move {
        let result = stream_from_core(&runtime_token, request, channel, cancellation.clone()).await;

        if let Err(error) = result {
            // Cancellation takes precedence when it races with a transport
            // or response-processing failure.
            if cancellation.is_cancelled() {
                let _ = error_channel.send(ChatStreamEvent::cancelled());
            } else {
                let _ = error_channel.send(ChatStreamEvent::error(error));
            }

            cancellation.cancel();
        }

        task_manager.finish(&task_stream_id);
    });

    Ok(())
}

/// Sends a non-streaming authenticated request to Foundry Core.
///
/// The endpoint is fixed. The runtime token never leaves Rust.
pub(crate) async fn chat(
    runtime: &CoreRuntime,
    request: &ChatCompletionRequest,
) -> Result<Value, String> {
    let client = reqwest::Client::builder()
        .timeout(INFERENCE_TIMEOUT)
        .connect_timeout(CONNECT_TIMEOUT)
        .no_proxy()
        .build()
        .map_err(|error| format!("Unable to initialize Core inference client: {error}"))?;

    let response = client
        .post(format!("{CORE_API_BASE_URL}/api/v1/providers/ollama/chat"))
        .bearer_auth(&runtime.token)
        .json(request)
        .send()
        .await
        .map_err(map_transport_error)?;

    let status = response.status();

    let body = response.text().await.map_err(map_transport_error)?;

    if !status.is_success() {
        let detail = extract_detail(&body);

        return Err(match status.as_u16() {
            401 => "Foundry Core rejected desktop authentication.".to_string(),
            404 => {
                detail.unwrap_or_else(|| "The requested model was not found by Ollama.".to_string())
            }
            422 => {
                detail.unwrap_or_else(|| "Foundry Core rejected the inference request.".to_string())
            }
            502 => detail.unwrap_or_else(|| {
                "Ollama returned an invalid or unsuccessful inference response.".to_string()
            }),
            503 => detail
                .unwrap_or_else(|| "The Ollama provider is currently unavailable.".to_string()),
            504 => detail.unwrap_or_else(|| "The Ollama inference request timed out.".to_string()),
            code => detail.unwrap_or_else(|| {
                format!("Foundry Core inference request failed with HTTP {code}.")
            }),
        });
    }

    serde_json::from_str::<Value>(&body)
        .map_err(|error| format!("Foundry Core returned invalid inference JSON: {error}"))
}

/// Executes the authenticated Core streaming request and relays NDJSON events.
async fn stream_from_core(
    runtime_token: &str,
    request: ChatCompletionRequest,
    channel: Channel<ChatStreamEvent>,
    cancellation: CancellationToken,
) -> Result<(), String> {
    if cancellation.is_cancelled() {
        let _ = channel.send(ChatStreamEvent::cancelled());
        return Ok(());
    }

    let client = reqwest::Client::builder()
        .timeout(INFERENCE_TIMEOUT)
        .connect_timeout(CONNECT_TIMEOUT)
        .no_proxy()
        .build()
        .map_err(|error| format!("Unable to initialize Core streaming client: {error}"))?;

    let request_future = client
        .post(format!(
            "{CORE_API_BASE_URL}/api/v1/providers/ollama/chat/stream"
        ))
        .bearer_auth(runtime_token)
        .json(&request)
        .send();

    let mut response = tokio::select! {
        _ = cancellation.cancelled() => {
            let _ = channel.send(ChatStreamEvent::cancelled());
            return Ok(());
        }
        result = request_future => {
            result.map_err(map_transport_error)?
        }
    };

    if !response.status().is_success() {
        let status = response.status();

        let body = tokio::select! {
            _ = cancellation.cancelled() => {
                let _ = channel.send(ChatStreamEvent::cancelled());
                return Ok(());
            }
            result = response.text() => {
                result.map_err(map_transport_error)?
            }
        };

        return Err(map_stream_http_error(status.as_u16(), &body));
    }

    let mut buffer: Vec<u8> = Vec::with_capacity(8 * 1024);
    let mut terminal_event_seen = false;

    loop {
        let chunk_result = tokio::select! {
            _ = cancellation.cancelled() => {
                let _ = channel.send(ChatStreamEvent::cancelled());
                return Ok(());
            }
            result = response.chunk() => result,
        };

        let Some(chunk) = chunk_result.map_err(map_transport_error)? else {
            break;
        };

        let lines = append_ndjson_chunk(&mut buffer, &chunk, MAX_NDJSON_LINE_BYTES)?;

        for line in lines {
            if line.iter().all(u8::is_ascii_whitespace) {
                continue;
            }

            if terminal_event_seen {
                return Err("Foundry Core sent data after a terminal streaming event.".to_string());
            }

            let Some(event) = parse_core_event(&line)? else {
                continue;
            };

            let is_terminal = matches!(event.event.as_str(), "completed" | "error");

            if channel.send(event).is_err() {
                cancellation.cancel();
                return Ok(());
            }

            if is_terminal {
                terminal_event_seen = true;
            }
        }

        if terminal_event_seen {
            // Data after the terminal event in the same HTTP chunk is invalid.
            if !buffer.iter().all(u8::is_ascii_whitespace) {
                return Err(
                    "Foundry Core sent trailing data after a terminal streaming event.".to_string(),
                );
            }

            break;
        }
    }

    // Some servers close the response without a final newline.
    if !terminal_event_seen
        && !buffer.is_empty()
        && let Some(event) = parse_core_event(&buffer)?
    {
        let is_terminal = matches!(event.event.as_str(), "completed" | "error");

        if channel.send(event).is_err() {
            cancellation.cancel();
            return Ok(());
        }

        terminal_event_seen = is_terminal;
    }

    if !terminal_event_seen {
        return Err("Foundry Core stream ended before completion.".to_string());
    }

    Ok(())
}

/// Appends an HTTP body chunk and extracts complete NDJSON lines.
///
/// The maximum line size is enforced while bytes are appended, before a
/// newline can cause an oversized line to be drained from the buffer.
fn append_ndjson_chunk(
    buffer: &mut Vec<u8>,
    chunk: &[u8],
    max_line_bytes: usize,
) -> Result<Vec<Vec<u8>>, String> {
    let mut lines = Vec::new();

    for byte in chunk {
        if *byte == b'\n' {
            if buffer.last() == Some(&b'\r') {
                buffer.pop();
            }

            lines.push(std::mem::take(buffer));
            continue;
        }

        if buffer.len() >= max_line_bytes {
            return Err("Foundry Core stream event exceeded the maximum allowed size.".to_string());
        }

        buffer.push(*byte);
    }

    Ok(lines)
}

/// Parses and validates one event received from Foundry Core.
fn parse_core_event(line: &[u8]) -> Result<Option<ChatStreamEvent>, String> {
    if line.iter().all(u8::is_ascii_whitespace) {
        return Ok(None);
    }

    let event: ChatStreamEvent = serde_json::from_slice(line)
        .map_err(|_| "Foundry Core returned an invalid streaming event.".to_string())?;

    if !matches!(event.event.as_str(), "token" | "completed" | "error") {
        return Err("Foundry Core returned an unsupported streaming event.".to_string());
    }

    if event.event == "token" && event.content.as_deref().is_none_or(str::is_empty) {
        return Err("Foundry Core returned a token event without content.".to_string());
    }

    if event.event == "error" && event.error.as_deref().is_none_or(str::is_empty) {
        return Err("Foundry Core returned an error event without a message.".to_string());
    }

    Ok(Some(event))
}

fn map_stream_http_error(status: u16, body: &str) -> String {
    let detail = extract_detail(body);

    match status {
        401 => "Foundry Core rejected desktop authentication.".to_string(),
        404 => detail.unwrap_or_else(|| "The requested model was not found by Ollama.".to_string()),
        422 => detail.unwrap_or_else(|| "Foundry Core rejected the streaming request.".to_string()),
        502 => detail
            .unwrap_or_else(|| "Ollama returned an unsuccessful streaming response.".to_string()),
        503 => {
            detail.unwrap_or_else(|| "The Ollama provider is currently unavailable.".to_string())
        }
        504 => detail.unwrap_or_else(|| "The Ollama streaming request timed out.".to_string()),
        code => detail
            .unwrap_or_else(|| format!("Foundry Core streaming request failed with HTTP {code}.")),
    }
}

fn extract_detail(body: &str) -> Option<String> {
    let value = serde_json::from_str::<Value>(body).ok()?;

    let detail = value
        .get("detail")
        .or_else(|| value.get("error"))?
        .as_str()?;

    let message: String = detail.chars().take(500).collect();

    if message.trim().is_empty() {
        None
    } else {
        Some(message)
    }
}

fn map_transport_error(error: reqwest::Error) -> String {
    if error.is_timeout() {
        "Foundry Core inference request timed out.".to_string()
    } else if error.is_connect() {
        "Unable to connect to Foundry Core.".to_string()
    } else {
        format!("Foundry Core inference transport failed: {error}")
    }
}

#[cfg(test)]
mod tests {
    use super::{
        ChatStreamEvent, MAX_NDJSON_LINE_BYTES, StreamingManager, append_ndjson_chunk,
        parse_core_event,
    };

    #[test]
    fn parses_token_event() {
        let line = br#"{"event":"token","content":"Hello","model":"qwen3.5:9b"}"#;

        let event = parse_core_event(line)
            .expect("event should parse")
            .expect("event should not be empty");

        assert_eq!(event.event, "token");
        assert_eq!(event.content.as_deref(), Some("Hello"));
        assert_eq!(event.model.as_deref(), Some("qwen3.5:9b"));
    }

    #[test]
    fn parses_completion_event_with_metrics() {
        let line = br#"{"event":"completed","model":"qwen3.5:9b","done_reason":"stop","eval_count":12,"eval_duration":900000000}"#;

        let event = parse_core_event(line)
            .expect("event should parse")
            .expect("event should not be empty");

        assert_eq!(event.event, "completed");
        assert_eq!(event.done_reason.as_deref(), Some("stop"));
        assert_eq!(event.eval_count, Some(12));
        assert_eq!(event.eval_duration, Some(900_000_000));
    }

    #[test]
    fn parses_error_event() {
        let line = br#"{"event":"error","error":"Ollama is unavailable."}"#;

        let event = parse_core_event(line)
            .expect("event should parse")
            .expect("event should not be empty");

        assert_eq!(event.event, "error");
        assert_eq!(event.error.as_deref(), Some("Ollama is unavailable."));
    }

    #[test]
    fn rejects_unknown_event_type() {
        let line = br#"{"event":"unknown"}"#;

        assert!(parse_core_event(line).is_err());
    }

    #[test]
    fn rejects_token_event_without_content() {
        let line = br#"{"event":"token"}"#;

        assert!(parse_core_event(line).is_err());
    }

    #[test]
    fn rejects_empty_token_content() {
        let line = br#"{"event":"token","content":""}"#;

        assert!(parse_core_event(line).is_err());
    }

    #[test]
    fn rejects_error_event_without_message() {
        let line = br#"{"event":"error"}"#;

        assert!(parse_core_event(line).is_err());
    }

    #[test]
    fn ignores_empty_ndjson_lines() {
        assert!(
            parse_core_event(b"  ")
                .expect("blank line should be valid")
                .is_none()
        );
    }

    #[test]
    fn extracts_complete_ndjson_lines_without_losing_remaining_bytes() {
        let mut buffer = Vec::new();

        let lines = append_ndjson_chunk(
            &mut buffer,
            b"{\"event\":\"token\"}\n{\"event\":\"completed\"}",
            1024,
        )
        .expect("chunk should be accepted");

        assert_eq!(lines.len(), 1);
        assert_eq!(lines[0], br#"{"event":"token"}"#);
        assert_eq!(buffer, br#"{"event":"completed"}"#);
    }

    #[test]
    fn supports_events_split_across_http_chunks() {
        let mut buffer = Vec::new();

        let first = append_ndjson_chunk(&mut buffer, br#"{"event":"tok"#, 1024)
            .expect("first chunk should be accepted");

        assert!(first.is_empty());

        let second = append_ndjson_chunk(&mut buffer, b"en\",\"content\":\"Hello\"}\n", 1024)
            .expect("second chunk should be accepted");

        assert_eq!(second.len(), 1);
        assert_eq!(
            parse_core_event(&second[0])
                .expect("event should parse")
                .expect("event should exist")
                .content
                .as_deref(),
            Some("Hello")
        );
    }

    #[test]
    fn supports_multiple_bounded_events_in_one_large_chunk() {
        let mut buffer = Vec::new();

        let lines = append_ndjson_chunk(&mut buffer, b"12345678\nabcdefgh\n", 8)
            .expect("each event is within the line limit");

        assert_eq!(lines, vec![b"12345678".to_vec(), b"abcdefgh".to_vec()]);
        assert!(buffer.is_empty());
    }

    #[test]
    fn rejects_oversized_line_before_newline() {
        let mut buffer = Vec::new();

        let result = append_ndjson_chunk(&mut buffer, b"12345\n", 4);

        assert!(result.is_err());
    }

    #[test]
    fn rejects_line_that_exceeds_production_limit() {
        let mut buffer = Vec::new();
        let oversized = vec![b'x'; MAX_NDJSON_LINE_BYTES + 1];

        let result = append_ndjson_chunk(&mut buffer, &oversized, MAX_NDJSON_LINE_BYTES);

        assert!(result.is_err());
    }

    #[test]
    fn accepts_crlf_delimiters() {
        let mut buffer = Vec::new();

        let lines = append_ndjson_chunk(&mut buffer, b"{\"event\":\"completed\"}\r\n", 1024)
            .expect("CRLF should be accepted");

        assert_eq!(lines.len(), 1);
        assert_eq!(lines[0], br#"{"event":"completed"}"#);
    }

    #[test]
    fn rejects_duplicate_stream_identifiers() {
        let manager = StreamingManager::default();

        let first = manager
            .register("stream-123")
            .expect("first registration should succeed");

        assert!(manager.register("stream-123").is_err());

        first.cancel();
        manager.finish("stream-123");
    }

    #[test]
    fn cancellation_marks_the_registered_stream() {
        let manager = StreamingManager::default();

        let cancellation = manager
            .register("stream-456")
            .expect("registration should succeed");

        assert!(manager.cancel("stream-456").expect("cancel should work"));
        assert!(cancellation.is_cancelled());

        manager.finish("stream-456");

        assert!(!manager.cancel("stream-456").expect("cancel should work"));
    }

    #[test]
    fn finish_removes_stream_from_registry() {
        let manager = StreamingManager::default();

        manager
            .register("stream-finish")
            .expect("registration should succeed");

        manager.finish("stream-finish");

        let active = manager.active.lock().expect("registry lock should work");
        assert!(!active.contains_key("stream-finish"));
    }

    #[test]
    fn cancel_all_cancels_every_registered_stream() {
        let manager = StreamingManager::default();

        let first = manager
            .register("stream-one")
            .expect("first registration should succeed");

        let second = manager
            .register("stream-two")
            .expect("second registration should succeed");

        manager
            .cancel_all()
            .expect("all streams should be cancelled");

        assert!(first.is_cancelled());
        assert!(second.is_cancelled());

        manager.finish("stream-one");
        manager.finish("stream-two");
    }

    #[test]
    fn rejects_invalid_stream_identifiers() {
        let manager = StreamingManager::default();

        assert!(manager.register("../invalid").is_err());
        assert!(manager.register("").is_err());
        assert!(manager.register("stream with spaces").is_err());
    }

    #[test]
    fn creates_cancelled_event() {
        let event = ChatStreamEvent::cancelled();

        assert_eq!(event.event, "cancelled");
        assert!(event.content.is_none());
        assert!(event.error.is_none());
    }
}
