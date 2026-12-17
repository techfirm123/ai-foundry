//! Authenticated agent-execution streaming and read APIs for the desktop bridge.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use tauri::ipc::Channel;
use tokio_util::sync::CancellationToken;

use super::CoreRuntime;

const CORE_API_BASE_URL: &str = "http://127.0.0.1:8765";
const AGENTS_ENDPOINT: &str = "/api/v1/agents";
const REQUEST_TIMEOUT: Duration = Duration::from_secs(8);
const STREAM_TIMEOUT: Duration = Duration::from_secs(310);
const CONNECT_TIMEOUT: Duration = Duration::from_secs(2);
const MAX_NDJSON_LINE_BYTES: usize = 1024 * 1024;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub struct AgentExecutionEvent {
    pub execution_id: String,
    pub sequence: u64,
    pub event: String,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub state: Option<String>,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub content: Option<String>,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_id: Option<String>,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tool_call_id: Option<String>,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approval_id: Option<String>,

    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,

    pub occurred_at: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum AgentExecutionStreamMessage {
    Event { event: AgentExecutionEvent },
    Error { message: String },
    Cancelled,
}

#[derive(Clone, Default)]
pub struct AgentExecutionStreamingManager {
    active: Arc<Mutex<HashMap<String, CancellationToken>>>,
}

impl AgentExecutionStreamingManager {
    fn register(&self, stream_id: &str) -> Result<CancellationToken, String> {
        if !is_valid_stream_id(stream_id) {
            return Err("Invalid agent execution stream identifier.".to_string());
        }

        let mut active = self
            .active
            .lock()
            .map_err(|_| "Agent execution stream registry lock is poisoned.".to_string())?;

        if active.contains_key(stream_id) {
            return Err(
                "An agent execution stream with this identifier already exists.".to_string(),
            );
        }

        let cancellation = CancellationToken::new();
        active.insert(stream_id.to_string(), cancellation.clone());

        Ok(cancellation)
    }

    /// Cancels one active stream. Returns false when it is unknown or finished.
    pub fn cancel(&self, stream_id: &str) -> Result<bool, String> {
        let active = self
            .active
            .lock()
            .map_err(|_| "Agent execution stream registry lock is poisoned.".to_string())?;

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

    /// Cancels all streams during desktop shutdown.
    pub fn cancel_all(&self) -> Result<(), String> {
        let active = self
            .active
            .lock()
            .map_err(|_| "Agent execution stream registry lock is poisoned.".to_string())?;

        for cancellation in active.values() {
            cancellation.cancel();
        }

        Ok(())
    }
}

/// Starts an execution and relays Core events through a Tauri channel.
pub(crate) fn start_agent_execution_stream(
    runtime: &CoreRuntime,
    manager: AgentExecutionStreamingManager,
    stream_id: String,
    agent_id: String,
    message: String,
    conversation_id: Option<String>,
    channel: Channel<AgentExecutionStreamMessage>,
) -> Result<(), String> {
    if !is_valid_agent_id(&agent_id) {
        return Err("Invalid agent identifier.".to_string());
    }

    if message.trim().is_empty() || message.chars().count() > 100_000 {
        return Err("Agent message must contain between 1 and 100000 characters.".to_string());
    }

    if conversation_id
        .as_ref()
        .is_some_and(|value| value.trim().is_empty() || value.chars().count() > 128)
    {
        return Err("Invalid agent conversation identifier.".to_string());
    }

    let cancellation = manager.register(&stream_id)?;
    let runtime_token = runtime.token.clone();
    let task_manager = manager.clone();
    let task_stream_id = stream_id;
    let error_channel = channel.clone();

    tauri::async_runtime::spawn(async move {
        let result = stream_from_core(
            &runtime_token,
            &agent_id,
            &message,
            conversation_id.as_deref(),
            channel,
            cancellation.clone(),
        )
        .await;

        if let Err(error) = result {
            if cancellation.is_cancelled() {
                let _ = error_channel.send(AgentExecutionStreamMessage::Cancelled);
            } else {
                let _ = error_channel.send(AgentExecutionStreamMessage::Error { message: error });
            }

            cancellation.cancel();
        }

        task_manager.finish(&task_stream_id);
    });

    Ok(())
}

/// Adds fixed, authenticated execution-read operations to CoreRuntime.
/// This child module can access the parent's private runtime token.
impl CoreRuntime {
    pub(crate) fn request_agent_execution_api_json(
        &self,
        method: reqwest::Method,
        endpoint: &str,
        query: &[(String, String)],
    ) -> Result<Value, String> {
        if !is_supported_execution_api_request(&method, endpoint) {
            return Err("Unsupported Foundry Core agent execution API request.".to_string());
        }

        if !query.is_empty() {
            let allowed_keys: &[&str] = if is_execution_events_endpoint(endpoint) {
                &["after_sequence", "limit"]
            } else {
                &[]
            };

            if allowed_keys.is_empty()
                || query
                    .iter()
                    .any(|(key, _)| !allowed_keys.contains(&key.as_str()))
            {
                return Err("Unsupported agent execution API query parameter.".to_string());
            }
        }

        let client = reqwest::blocking::Client::builder()
            .timeout(REQUEST_TIMEOUT)
            .connect_timeout(CONNECT_TIMEOUT)
            .no_proxy()
            .build()
            .map_err(|error| format!("Unable to initialize Core API client: {error}"))?;

        let mut request = client
            .request(method, format!("{CORE_API_BASE_URL}{endpoint}"))
            .bearer_auth(&self.token);

        if !query.is_empty() {
            request = request.query(query);
        }

        let response = request.send().map_err(|error| {
            if error.is_timeout() {
                "Foundry Core agent execution request timed out.".to_string()
            } else if error.is_connect() {
                "Unable to connect to Foundry Core.".to_string()
            } else {
                format!("Foundry Core agent execution request failed: {error}")
            }
        })?;

        let status = response.status();
        let body = response
            .text()
            .map_err(|error| format!("Unable to read Foundry Core response: {error}"))?;

        if !status.is_success() {
            return Err(map_http_error(status.as_u16(), &body));
        }

        serde_json::from_str(&body)
            .map_err(|error| format!("Foundry Core returned invalid execution JSON: {error}"))
    }
}

async fn stream_from_core(
    runtime_token: &str,
    agent_id: &str,
    message: &str,
    conversation_id: Option<&str>,
    channel: Channel<AgentExecutionStreamMessage>,
    cancellation: CancellationToken,
) -> Result<(), String> {
    if cancellation.is_cancelled() {
        let _ = channel.send(AgentExecutionStreamMessage::Cancelled);
        return Ok(());
    }

    let client = reqwest::Client::builder()
        .timeout(STREAM_TIMEOUT)
        .connect_timeout(CONNECT_TIMEOUT)
        .no_proxy()
        .build()
        .map_err(|error| format!("Unable to initialize agent execution client: {error}"))?;

    let endpoint = format!("{AGENTS_ENDPOINT}/{agent_id}/executions");
    let payload = json!({
        "agent_id": agent_id,
        "message": message,
        "conversation_id": conversation_id,
    });

    let request = client
        .post(format!("{CORE_API_BASE_URL}{endpoint}"))
        .bearer_auth(runtime_token)
        .json(&payload)
        .send();

    let mut response = tokio::select! {
        _ = cancellation.cancelled() => {
            let _ = channel.send(AgentExecutionStreamMessage::Cancelled);
            return Ok(());
        }
        result = request => result.map_err(map_transport_error)?,
    };

    if !response.status().is_success() {
        let status = response.status();

        let body = tokio::select! {
            _ = cancellation.cancelled() => {
                let _ = channel.send(AgentExecutionStreamMessage::Cancelled);
                return Ok(());
            }
            result = response.text() => result.map_err(map_transport_error)?,
        };

        return Err(map_http_error(status.as_u16(), &body));
    }

    let mut buffer = Vec::with_capacity(8 * 1024);
    let mut expected_sequence = 1_u64;
    let mut execution_id: Option<String> = None;
    let mut terminal_event_seen = false;

    loop {
        let chunk_result = tokio::select! {
            _ = cancellation.cancelled() => {
                let _ = channel.send(AgentExecutionStreamMessage::Cancelled);
                return Ok(());
            }
            result = response.chunk() => result,
        };

        let Some(chunk) = chunk_result.map_err(map_transport_error)? else {
            break;
        };

        let lines = append_ndjson_chunk(&mut buffer, &chunk)?;

        for line in lines {
            if line.iter().all(u8::is_ascii_whitespace) {
                continue;
            }

            if terminal_event_seen {
                return Err("Foundry Core sent data after a terminal agent event.".to_string());
            }

            let event =
                parse_agent_execution_event(&line, execution_id.as_deref(), expected_sequence)?;

            if execution_id.is_none() {
                execution_id = Some(event.execution_id.clone());
            }

            let is_terminal = is_terminal_event(&event.event);

            if channel
                .send(AgentExecutionStreamMessage::Event { event })
                .is_err()
            {
                cancellation.cancel();
                return Ok(());
            }

            if is_terminal {
                terminal_event_seen = true;
            } else {
                expected_sequence = expected_sequence.checked_add(1).ok_or_else(|| {
                    "Agent execution event sequence exceeded its supported range.".to_string()
                })?;
            }
        }

        if terminal_event_seen {
            if !buffer.iter().all(u8::is_ascii_whitespace) {
                return Err(
                    "Foundry Core sent trailing data after a terminal agent event.".to_string(),
                );
            }
            break;
        }
    }

    // Accept a final event even when the HTTP body does not end in a newline.
    if !terminal_event_seen && !buffer.is_empty() {
        let event =
            parse_agent_execution_event(&buffer, execution_id.as_deref(), expected_sequence)?;

        terminal_event_seen = is_terminal_event(&event.event);

        if channel
            .send(AgentExecutionStreamMessage::Event { event })
            .is_err()
        {
            cancellation.cancel();
            return Ok(());
        }
    }

    if !terminal_event_seen {
        return Err("Foundry Core agent stream ended before a terminal event.".to_string());
    }

    Ok(())
}

fn append_ndjson_chunk(buffer: &mut Vec<u8>, chunk: &[u8]) -> Result<Vec<Vec<u8>>, String> {
    let mut lines = Vec::new();

    for byte in chunk {
        if *byte == b'\n' {
            if buffer.last() == Some(&b'\r') {
                buffer.pop();
            }
            lines.push(std::mem::take(buffer));
            continue;
        }

        if buffer.len() >= MAX_NDJSON_LINE_BYTES {
            return Err("Foundry Core agent event exceeded the maximum allowed size.".to_string());
        }

        buffer.push(*byte);
    }

    Ok(lines)
}

fn parse_agent_execution_event(
    line: &[u8],
    expected_execution_id: Option<&str>,
    expected_sequence: u64,
) -> Result<AgentExecutionEvent, String> {
    let event: AgentExecutionEvent = serde_json::from_slice(line)
        .map_err(|_| "Foundry Core returned an invalid agent execution event.".to_string())?;

    if !is_valid_execution_id(&event.execution_id) {
        return Err("Foundry Core returned an invalid execution identifier.".to_string());
    }

    if expected_execution_id.is_some_and(|expected| event.execution_id != expected) {
        return Err("Foundry Core returned an event for a different execution.".to_string());
    }

    if expected_execution_id.is_none() && event.event != "run_started" {
        return Err("Foundry Core agent stream did not begin with run_started.".to_string());
    }

    if event.sequence != expected_sequence {
        return Err("Foundry Core returned an out-of-order agent execution event.".to_string());
    }

    if !matches!(
        event.event.as_str(),
        "run_started"
            | "state_changed"
            | "message_delta"
            | "approval_required"
            | "tool_started"
            | "tool_completed"
            | "run_completed"
            | "run_failed"
            | "run_cancelled"
    ) {
        return Err("Foundry Core returned an unsupported agent execution event.".to_string());
    }

    if event.occurred_at.trim().is_empty() {
        return Err("Foundry Core returned an event without an occurrence timestamp.".to_string());
    }

    if event.event == "message_delta" && event.content.as_deref().is_none_or(str::is_empty) {
        return Err("Foundry Core returned a message event without content.".to_string());
    }

    if event.event == "state_changed" && event.state.is_none() {
        return Err("Foundry Core returned a state event without a state.".to_string());
    }

    if matches!(event.event.as_str(), "tool_started" | "tool_completed")
        && (event.tool_id.is_none() || event.tool_call_id.is_none())
    {
        return Err("Foundry Core returned an incomplete tool event.".to_string());
    }

    if event.event == "approval_required"
        && (event.tool_id.is_none() || event.tool_call_id.is_none() || event.approval_id.is_none())
    {
        return Err("Foundry Core returned an incomplete approval event.".to_string());
    }

    if event.event == "run_failed" && event.error.as_deref().is_none_or(str::is_empty) {
        return Err("Foundry Core returned a failure event without an error.".to_string());
    }

    Ok(event)
}

fn is_terminal_event(event: &str) -> bool {
    matches!(event, "run_completed" | "run_failed" | "run_cancelled")
}

fn is_supported_execution_api_request(method: &reqwest::Method, endpoint: &str) -> bool {
    let Some(path) = endpoint.strip_prefix("/api/v1/agents/executions/") else {
        return false;
    };

    let mut segments = path.split('/');
    let Some(execution_id) = segments.next() else {
        return false;
    };

    if !is_valid_execution_id(execution_id) {
        return false;
    }

    match (segments.next(), segments.next()) {
        (None, None) => method == reqwest::Method::GET,
        (Some("events"), None) => method == reqwest::Method::GET,
        _ => false,
    }
}

fn is_execution_events_endpoint(endpoint: &str) -> bool {
    endpoint
        .strip_prefix("/api/v1/agents/executions/")
        .is_some_and(|path| path.ends_with("/events"))
}

fn is_valid_agent_id(agent_id: &str) -> bool {
    let Some(suffix) = agent_id.strip_prefix("agent-") else {
        return false;
    };

    suffix.len() == 32
        && suffix
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn is_valid_execution_id(execution_id: &str) -> bool {
    !execution_id.is_empty()
        && execution_id.len() <= 64
        && execution_id.as_bytes()[0].is_ascii_alphanumeric()
        && execution_id
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'_' | b'-'))
}

fn is_valid_stream_id(stream_id: &str) -> bool {
    !stream_id.is_empty()
        && stream_id.len() <= 128
        && stream_id
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')
}

fn map_http_error(status: u16, body: &str) -> String {
    let detail = extract_detail(body);

    match status {
        401 => "Foundry Core rejected desktop authentication.".to_string(),
        404 => {
            detail.unwrap_or_else(|| "The requested agent or execution was not found.".to_string())
        }
        409 => detail.unwrap_or_else(|| {
            "The agent execution request conflicts with the current state.".to_string()
        }),
        422 => detail
            .unwrap_or_else(|| "Foundry Core rejected the agent execution request.".to_string()),
        503 => detail.unwrap_or_else(|| "Foundry Core is currently unavailable.".to_string()),
        code => detail
            .unwrap_or_else(|| format!("Foundry Core agent API request failed with HTTP {code}.")),
    }
}

fn extract_detail(body: &str) -> Option<String> {
    let value = serde_json::from_str::<Value>(body).ok()?;
    let detail = value
        .get("detail")
        .or_else(|| value.get("error"))?
        .as_str()?;

    let message: String = detail.chars().take(500).collect();
    (!message.trim().is_empty()).then_some(message)
}

fn map_transport_error(error: reqwest::Error) -> String {
    if error.is_timeout() {
        "Foundry Core agent execution request timed out.".to_string()
    } else if error.is_connect() {
        "Unable to connect to Foundry Core.".to_string()
    } else {
        format!("Foundry Core agent execution transport failed: {error}")
    }
}

#[cfg(test)]
mod tests {
    use super::{
        AgentExecutionStreamingManager, append_ndjson_chunk, is_supported_execution_api_request,
        is_valid_agent_id, is_valid_execution_id, is_valid_stream_id, parse_agent_execution_event,
    };

    const EXECUTION_ID: &str = "execution-0123456789abcdef0123456789abcdef";

    #[test]
    fn accepts_generated_agent_identifiers() {
        assert!(is_valid_agent_id("agent-0123456789abcdef0123456789abcdef"));
        assert!(!is_valid_agent_id("../agents"));
    }

    #[test]
    fn validates_execution_and_stream_identifiers() {
        assert!(is_valid_execution_id(EXECUTION_ID));
        assert!(!is_valid_execution_id("../execution"));
        assert!(is_valid_stream_id("stream-123_abc"));
        assert!(!is_valid_stream_id("stream with spaces"));
    }

    #[test]
    fn allowlist_accepts_only_execution_reads() {
        assert!(is_supported_execution_api_request(
            &reqwest::Method::GET,
            &format!("/api/v1/agents/executions/{EXECUTION_ID}")
        ));
        assert!(is_supported_execution_api_request(
            &reqwest::Method::GET,
            &format!("/api/v1/agents/executions/{EXECUTION_ID}/events")
        ));
        assert!(!is_supported_execution_api_request(
            &reqwest::Method::POST,
            &format!("/api/v1/agents/executions/{EXECUTION_ID}")
        ));
        assert!(!is_supported_execution_api_request(
            &reqwest::Method::GET,
            "/api/v1/admin"
        ));
    }

    #[test]
    fn accepts_ordered_message_delta_event() {
        let line = br#"{"execution_id":"execution-0123456789abcdef0123456789abcdef","sequence":2,"event":"message_delta","content":"Hello","occurred_at":"2026-12-17T10:00:00Z"}"#;
        let event = parse_agent_execution_event(line, Some(EXECUTION_ID), 2)
            .expect("event should be valid");

        assert_eq!(event.event, "message_delta");
        assert_eq!(event.content.as_deref(), Some("Hello"));
    }

    #[test]
    fn rejects_events_for_another_execution_or_wrong_sequence() {
        let line = br#"{"execution_id":"execution-0123456789abcdef0123456789abcdef","sequence":3,"event":"run_started","occurred_at":"2026-12-17T10:00:00Z"}"#;
        assert!(parse_agent_execution_event(line, Some(EXECUTION_ID), 1).is_err());
    }

    #[test]
    fn rejects_unknown_or_incomplete_event_types() {
        let unknown = br#"{"execution_id":"execution-0123456789abcdef0123456789abcdef","sequence":1,"event":"unknown","occurred_at":"2026-12-17T10:00:00Z"}"#;
        assert!(parse_agent_execution_event(unknown, Some(EXECUTION_ID), 1).is_err());

        let missing_content = br#"{"execution_id":"execution-0123456789abcdef0123456789abcdef","sequence":1,"event":"message_delta","occurred_at":"2026-12-17T10:00:00Z"}"#;
        assert!(parse_agent_execution_event(missing_content, Some(EXECUTION_ID), 1).is_err());
    }

    #[test]
    fn bounds_ndjson_lines_and_supports_crlf() {
        let mut buffer = Vec::new();
        let lines =
            append_ndjson_chunk(&mut buffer, b"first\r\nsecond\n").expect("lines should be valid");

        assert_eq!(lines, vec![b"first".to_vec(), b"second".to_vec()]);
        assert!(buffer.is_empty());

        let mut oversized = Vec::new();
        assert!(append_ndjson_chunk(&mut oversized, &vec![b'x'; 1024 * 1024 + 1]).is_err());
    }

    #[test]
    fn manager_rejects_duplicate_streams_and_cancels_registered_streams() {
        let manager = AgentExecutionStreamingManager::default();
        let cancellation = manager
            .register("stream-123")
            .expect("registration should succeed");

        assert!(manager.register("stream-123").is_err());
        assert!(manager.cancel("stream-123").expect("cancel should work"));
        assert!(cancellation.is_cancelled());

        manager.finish("stream-123");
        assert!(!manager.cancel("stream-123").expect("cancel should work"));
    }
}
