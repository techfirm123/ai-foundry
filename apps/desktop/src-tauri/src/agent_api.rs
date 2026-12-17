use serde_json::{Value, json};

use crate::core_runtime::CoreRuntime;

const AGENTS_ENDPOINT: &str = "/api/v1/agents";
const EXECUTIONS_ENDPOINT: &str = "/api/v1/agents/executions";

/// Creates an agent definition.
pub fn create_agent(runtime: &CoreRuntime, request: Value) -> Result<Value, String> {
    runtime.request_agent_api_json(reqwest::Method::POST, AGENTS_ENDPOINT, &[], Some(&request))
}

/// Lists agent definitions with optional status filtering.
pub fn list_agents(
    runtime: &CoreRuntime,
    status: Option<&str>,
    limit: u32,
    offset: u32,
) -> Result<Value, String> {
    if let Some(status) = status
        && !matches!(status, "draft" | "active" | "archived")
    {
        return Err("Unsupported agent status filter.".to_string());
    }

    if !(1..=200).contains(&limit) {
        return Err("Agent list limit must be between 1 and 200.".to_string());
    }

    let mut query = vec![
        ("limit".to_string(), limit.to_string()),
        ("offset".to_string(), offset.to_string()),
    ];

    if let Some(status) = status {
        query.push(("status".to_string(), status.to_string()));
    }

    runtime.request_agent_api_json(reqwest::Method::GET, AGENTS_ENDPOINT, &query, None)
}

/// Retrieves one agent definition.
pub fn get_agent(runtime: &CoreRuntime, agent_id: &str) -> Result<Value, String> {
    let endpoint = agent_endpoint(agent_id, None)?;

    runtime.request_agent_api_json(reqwest::Method::GET, &endpoint, &[], None)
}

/// Updates an agent definition using optimistic version checking.
pub fn update_agent(
    runtime: &CoreRuntime,
    agent_id: &str,
    request: Value,
) -> Result<Value, String> {
    let endpoint = agent_endpoint(agent_id, None)?;

    runtime.request_agent_api_json(reqwest::Method::PUT, &endpoint, &[], Some(&request))
}

/// Activates an agent definition.
pub fn activate_agent(
    runtime: &CoreRuntime,
    agent_id: &str,
    expected_version: u64,
) -> Result<Value, String> {
    let endpoint = agent_endpoint(agent_id, Some("activate"))?;
    let request = json!({ "expected_version": expected_version });

    runtime.request_agent_api_json(reqwest::Method::POST, &endpoint, &[], Some(&request))
}

/// Archives an agent definition.
pub fn archive_agent(
    runtime: &CoreRuntime,
    agent_id: &str,
    expected_version: u64,
) -> Result<Value, String> {
    let endpoint = agent_endpoint(agent_id, Some("archive"))?;
    let request = json!({ "expected_version": expected_version });

    runtime.request_agent_api_json(reqwest::Method::POST, &endpoint, &[], Some(&request))
}

/// Retrieves the durable status of one agent execution.
pub fn get_agent_execution(runtime: &CoreRuntime, execution_id: &str) -> Result<Value, String> {
    let endpoint = execution_endpoint(execution_id, false)?;

    runtime.request_agent_execution_api_json(reqwest::Method::GET, &endpoint, &[])
}

/// Replays persisted execution events after the supplied sequence cursor.
pub fn list_agent_execution_events(
    runtime: &CoreRuntime,
    execution_id: &str,
    after_sequence: u64,
    limit: u32,
) -> Result<Value, String> {
    if limit == 0 {
        return Err("Agent execution event limit must be at least 1.".to_string());
    }

    let endpoint = execution_endpoint(execution_id, true)?;
    let query = vec![
        ("after_sequence".to_string(), after_sequence.to_string()),
        ("limit".to_string(), limit.to_string()),
    ];

    runtime.request_agent_execution_api_json(reqwest::Method::GET, &endpoint, &query)
}

fn agent_endpoint(agent_id: &str, action: Option<&str>) -> Result<String, String> {
    if !is_valid_agent_id(agent_id) {
        return Err("Invalid agent identifier.".to_string());
    }

    match action {
        None => Ok(format!("{AGENTS_ENDPOINT}/{agent_id}")),
        Some("activate") => Ok(format!("{AGENTS_ENDPOINT}/{agent_id}/activate")),
        Some("archive") => Ok(format!("{AGENTS_ENDPOINT}/{agent_id}/archive")),
        Some(_) => Err("Unsupported agent action.".to_string()),
    }
}

fn execution_endpoint(execution_id: &str, events: bool) -> Result<String, String> {
    if !is_valid_execution_id(execution_id) {
        return Err("Invalid agent execution identifier.".to_string());
    }

    if events {
        Ok(format!("{EXECUTIONS_ENDPOINT}/{execution_id}/events"))
    } else {
        Ok(format!("{EXECUTIONS_ENDPOINT}/{execution_id}"))
    }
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

#[cfg(test)]
mod tests {
    use super::{
        AGENTS_ENDPOINT, EXECUTIONS_ENDPOINT, agent_endpoint, execution_endpoint, is_valid_agent_id,
    };

    const VALID_AGENT_ID: &str = "agent-0123456789abcdef0123456789abcdef";
    const VALID_EXECUTION_ID: &str = "execution-0123456789abcdef0123456789abcdef";

    #[test]
    fn accepts_generated_agent_identifier() {
        assert!(is_valid_agent_id(VALID_AGENT_ID));
    }

    #[test]
    fn rejects_malformed_agent_identifiers() {
        assert!(!is_valid_agent_id("agent-123"));
        assert!(!is_valid_agent_id("../agents"));
        assert!(!is_valid_agent_id("agent-0123456789ABCDEF0123456789ABCDEF"));
        assert!(!is_valid_agent_id("other-0123456789abcdef0123456789abcdef"));
    }

    #[test]
    fn builds_agent_resource_endpoint() {
        assert_eq!(
            agent_endpoint(VALID_AGENT_ID, None).expect("endpoint should be valid"),
            format!("{AGENTS_ENDPOINT}/{VALID_AGENT_ID}")
        );
    }

    #[test]
    fn builds_supported_agent_action_endpoints() {
        assert_eq!(
            agent_endpoint(VALID_AGENT_ID, Some("activate"))
                .expect("activation endpoint should be valid"),
            format!("{AGENTS_ENDPOINT}/{VALID_AGENT_ID}/activate")
        );

        assert_eq!(
            agent_endpoint(VALID_AGENT_ID, Some("archive"))
                .expect("archive endpoint should be valid"),
            format!("{AGENTS_ENDPOINT}/{VALID_AGENT_ID}/archive")
        );
    }

    #[test]
    fn rejects_unsupported_agent_actions() {
        assert!(agent_endpoint(VALID_AGENT_ID, Some("delete")).is_err());
    }

    #[test]
    fn rejects_path_injection_in_agent_identifier() {
        assert!(agent_endpoint("../other", None).is_err());
    }

    #[test]
    fn builds_execution_status_and_event_endpoints() {
        assert_eq!(
            execution_endpoint(VALID_EXECUTION_ID, false).expect("status path should be valid"),
            format!("{EXECUTIONS_ENDPOINT}/{VALID_EXECUTION_ID}")
        );

        assert_eq!(
            execution_endpoint(VALID_EXECUTION_ID, true).expect("events path should be valid"),
            format!("{EXECUTIONS_ENDPOINT}/{VALID_EXECUTION_ID}/events")
        );
    }

    #[test]
    fn rejects_path_injection_in_execution_identifier() {
        assert!(execution_endpoint("../other", false).is_err());
    }
}
