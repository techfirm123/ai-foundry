// Foundry Core process lifecycle management.

use serde::Serialize;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

#[cfg(debug_assertions)]
use std::path::PathBuf;

pub(crate) mod agent_execution;
pub(crate) mod inference;

const CORE_HOST: &str = "127.0.0.1";
const CORE_PORT: u16 = 8765;

const STARTUP_TIMEOUT: Duration = Duration::from_secs(20);
const STARTUP_POLL_INTERVAL: Duration = Duration::from_millis(200);
const CONNECT_TIMEOUT: Duration = Duration::from_millis(500);
const IO_TIMEOUT: Duration = Duration::from_secs(2);

const SHUTDOWN_TIMEOUT: Duration = Duration::from_secs(5);
const SHUTDOWN_POLL_INTERVAL: Duration = Duration::from_millis(50);

/// Current state of the managed Foundry Core runtime.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum CoreRuntimeState {
    Running,
    Stopped,
    Degraded,
}

/// Safe runtime information exposed to the desktop frontend.
/// The authentication token is deliberately excluded.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CoreRuntimeStatus {
    pub state: CoreRuntimeState,
    pub process_running: bool,
    pub api_healthy: bool,
    pub message: &'static str,
}

impl CoreRuntimeStatus {
    fn from_checks(process_running: bool, health_result: Result<bool, String>) -> Self {
        if !process_running {
            return Self {
                state: CoreRuntimeState::Stopped,
                process_running: false,
                api_healthy: false,
                message: "Foundry Core process is not running.",
            };
        }

        match health_result {
            Ok(true) => Self {
                state: CoreRuntimeState::Running,
                process_running: true,
                api_healthy: true,
                message: "Foundry Core is running and responding to authenticated health checks.",
            },
            Ok(false) | Err(_) => Self {
                state: CoreRuntimeState::Degraded,
                process_running: true,
                api_healthy: false,
                message: "Foundry Core is running, but its authenticated health check is failing.",
            },
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum TerminationMode {
    AlreadyExited,
    Graceful,
    Forced,
}

/// Owns the Foundry Core child process and its private runtime token.
pub struct CoreRuntime {
    child: Mutex<Option<Child>>,
    token: String,
}

impl CoreRuntime {
    /// Starts Foundry Core and waits for its authenticated health endpoint.
    pub fn start() -> Result<Self, String> {
        let token = generate_runtime_token()?;
        let mut command = build_core_command(&token)?;

        eprintln!("[AI Foundry] Starting Foundry Core...");

        let mut child = command
            .spawn()
            .map_err(|error| format!("Unable to start Foundry Core: {error}"))?;

        if let Err(startup_error) = wait_until_ready(&mut child, &token) {
            let cleanup_result = terminate_child(&mut child, SHUTDOWN_TIMEOUT);

            let cleanup_message = match cleanup_result {
                Ok(TerminationMode::AlreadyExited | TerminationMode::Graceful) => {
                    "Startup process cleaned up.".to_string()
                }
                Ok(TerminationMode::Forced) => {
                    "Startup process required forced termination.".to_string()
                }
                Err(error) => {
                    format!("Startup process cleanup also failed: {error}")
                }
            };

            return Err(format!(
                "Foundry Core startup failed: {startup_error} {cleanup_message}"
            ));
        }

        eprintln!("[AI Foundry] Foundry Core is ready.");

        Ok(Self {
            child: Mutex::new(Some(child)),
            token,
        })
    }

    /// Returns a sanitized snapshot of process and API health.
    pub fn status(&self) -> Result<CoreRuntimeStatus, String> {
        let process_running = self.is_process_running()?;

        let health_result = if process_running {
            self.authenticated_health_check()
        } else {
            Ok(false)
        };

        Ok(CoreRuntimeStatus::from_checks(
            process_running,
            health_result,
        ))
    }

    /// Checks whether Core is running.
    /// An exited child is removed and reaped.
    pub fn is_process_running(&self) -> Result<bool, String> {
        let mut child_guard = self
            .child
            .lock()
            .map_err(|_| "Foundry Core process lock is poisoned".to_string())?;

        let process_status = match child_guard.as_mut() {
            Some(child) => child.try_wait(),
            None => return Ok(false),
        };

        match process_status {
            Ok(None) => Ok(true),
            Ok(Some(_)) => {
                if let Some(mut exited_child) = child_guard.take() {
                    exited_child.wait().map_err(|error| {
                        format!("Unable to reap exited Foundry Core process: {error}")
                    })?;
                }

                eprintln!("[AI Foundry] Foundry Core exited unexpectedly.");
                Ok(false)
            }
            Err(error) => Err(format!("Unable to inspect Foundry Core process: {error}")),
        }
    }

    /// Performs an authenticated health check with the private token.
    pub fn authenticated_health_check(&self) -> Result<bool, String> {
        probe_core(&self.token)
    }

    /// Retrieves Ollama provider status from the authenticated Core API.
    pub(crate) fn get_ollama_provider_status_json(&self) -> Result<serde_json::Value, String> {
        self.get_core_api_json("/api/v1/providers/ollama")
    }

    /// Retrieves installed Ollama models from the authenticated Core API.
    pub(crate) fn list_ollama_models_json(&self) -> Result<serde_json::Value, String> {
        self.get_core_api_json("/api/v1/providers/ollama/models")
    }

    /// Performs an authenticated request to a fixed local Core API endpoint.
    fn get_core_api_json(&self, endpoint: &str) -> Result<serde_json::Value, String> {
        const CORE_API_BASE_URL: &str = "http://127.0.0.1:8765";

        // Only explicitly supported internal endpoints are permitted.
        if !matches!(
            endpoint,
            "/api/v1/providers/ollama" | "/api/v1/providers/ollama/models"
        ) {
            return Err("Unsupported Foundry Core API endpoint.".to_string());
        }

        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(8))
            .connect_timeout(Duration::from_secs(2))
            .no_proxy()
            .build()
            .map_err(|error| format!("Unable to initialize Core API client: {error}"))?;

        let response = client
            .get(format!("{CORE_API_BASE_URL}{endpoint}"))
            .bearer_auth(&self.token)
            .send()
            .map_err(|error| {
                if error.is_timeout() {
                    "Foundry Core API request timed out.".to_string()
                } else if error.is_connect() {
                    "Unable to connect to Foundry Core.".to_string()
                } else {
                    format!("Foundry Core API request failed: {error}")
                }
            })?;

        let status = response.status();
        let body = response
            .text()
            .map_err(|error| format!("Unable to read Foundry Core API response: {error}"))?;

        if !status.is_success() {
            let detail = serde_json::from_str::<serde_json::Value>(&body)
                .ok()
                .and_then(|value| {
                    value
                        .get("detail")
                        .and_then(serde_json::Value::as_str)
                        .map(str::to_string)
                });

            return Err(match status.as_u16() {
                401 => "Foundry Core rejected desktop authentication.".to_string(),
                503 => detail.unwrap_or_else(|| {
                    "The requested provider is currently unavailable.".to_string()
                }),
                code => detail.unwrap_or_else(|| format!("Foundry Core returned HTTP {code}.")),
            });
        }

        serde_json::from_str(&body)
            .map_err(|error| format!("Foundry Core returned an invalid JSON response: {error}"))
    }

    /// Performs a narrowly allowlisted authenticated agent-management request.
    ///
    /// The runtime token remains inside CoreRuntime and is never returned
    /// to the frontend or exposed through Tauri IPC.
    pub(crate) fn request_agent_api_json(
        &self,
        method: reqwest::Method,
        endpoint: &str,
        query: &[(String, String)],
        payload: Option<&serde_json::Value>,
    ) -> Result<serde_json::Value, String> {
        if !is_supported_agent_api_request(&method, endpoint) {
            return Err("Unsupported Foundry Core agent API request.".to_string());
        }

        if !query.is_empty() {
            if endpoint != "/api/v1/agents" || method != reqwest::Method::GET {
                return Err("Query parameters are not supported for this endpoint.".to_string());
            }

            if query
                .iter()
                .any(|(key, _)| !matches!(key.as_str(), "status" | "limit" | "offset"))
            {
                return Err("Unsupported agent API query parameter.".to_string());
            }
        }

        let requires_payload = method == reqwest::Method::POST || method == reqwest::Method::PUT;

        if requires_payload != payload.is_some() {
            return Err("Invalid agent API request payload.".to_string());
        }

        const CORE_API_BASE_URL: &str = "http://127.0.0.1:8765";

        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(8))
            .connect_timeout(Duration::from_secs(2))
            .no_proxy()
            .build()
            .map_err(|error| format!("Unable to initialize Core API client: {error}"))?;

        let mut request = client
            .request(method, format!("{CORE_API_BASE_URL}{endpoint}"))
            .bearer_auth(&self.token);

        if !query.is_empty() {
            request = request.query(query);
        }

        if let Some(payload) = payload {
            request = request.json(payload);
        }

        let response = request.send().map_err(|error| {
            if error.is_timeout() {
                "Foundry Core agent API request timed out.".to_string()
            } else if error.is_connect() {
                "Unable to connect to Foundry Core.".to_string()
            } else {
                format!("Foundry Core agent API request failed: {error}")
            }
        })?;

        let status = response.status();
        let body = response
            .text()
            .map_err(|error| format!("Unable to read Foundry Core response: {error}"))?;

        if !status.is_success() {
            let detail = serde_json::from_str::<serde_json::Value>(&body)
                .ok()
                .and_then(|value| {
                    value
                        .get("detail")
                        .and_then(serde_json::Value::as_str)
                        .map(str::to_string)
                });

            return Err(match status.as_u16() {
                401 => "Foundry Core rejected desktop authentication.".to_string(),
                503 => detail.unwrap_or_else(|| {
                    "Foundry Core service is currently unavailable.".to_string()
                }),
                code => detail.unwrap_or_else(|| format!("Foundry Core returned HTTP {code}.")),
            });
        }

        if body.trim().is_empty() {
            return Ok(serde_json::Value::Null);
        }

        serde_json::from_str(&body)
            .map_err(|error| format!("Foundry Core returned invalid JSON: {error}"))
    }

    /// Stops Foundry Core gracefully, with a bounded forced fallback.
    pub fn shutdown(&self) -> Result<(), String> {
        let child = {
            let mut child_guard = self
                .child
                .lock()
                .map_err(|_| "Foundry Core process lock is poisoned".to_string())?;

            child_guard.take()
        };

        let Some(mut child) = child else {
            return Ok(());
        };

        match terminate_child(&mut child, SHUTDOWN_TIMEOUT)? {
            TerminationMode::AlreadyExited => {
                eprintln!("[AI Foundry] Foundry Core was already stopped.");
            }
            TerminationMode::Graceful => {
                eprintln!("[AI Foundry] Foundry Core stopped gracefully.");
            }
            TerminationMode::Forced => {
                eprintln!(
                    "[AI Foundry] Foundry Core exceeded the shutdown timeout \
                     and was forcefully terminated."
                );
            }
        }

        Ok(())
    }
}

impl Drop for CoreRuntime {
    fn drop(&mut self) {
        let child_slot = match self.child.get_mut() {
            Ok(slot) => slot,
            Err(poisoned) => poisoned.into_inner(),
        };

        if let Some(mut child) = child_slot.take()
            && let Err(error) = terminate_child(&mut child, SHUTDOWN_TIMEOUT)
        {
            eprintln!("[AI Foundry] Core cleanup during drop failed: {error}");
        }
    }
}

/// Generates a 256-bit cryptographically secure token encoded as hexadecimal.
fn generate_runtime_token() -> Result<String, String> {
    let mut bytes = [0_u8; 32];

    getrandom::fill(&mut bytes)
        .map_err(|error| format!("Unable to generate runtime authentication token: {error}"))?;

    let hex_chars = b"0123456789abcdef";
    let mut token = String::with_capacity(64);

    for byte in bytes {
        token.push(hex_chars[(byte >> 4) as usize] as char);
        token.push(hex_chars[(byte & 0x0f) as usize] as char);
    }

    Ok(token)
}

/// Restricts the authenticated agent bridge to known API operations.
fn is_supported_agent_api_request(method: &reqwest::Method, endpoint: &str) -> bool {
    const AGENTS_ENDPOINT: &str = "/api/v1/agents";

    if endpoint == AGENTS_ENDPOINT {
        return method == reqwest::Method::GET || method == reqwest::Method::POST;
    }

    let Some(path) = endpoint.strip_prefix("/api/v1/agents/") else {
        return false;
    };

    let mut segments = path.split('/');

    let Some(agent_id) = segments.next() else {
        return false;
    };

    if !is_generated_agent_id(agent_id) {
        return false;
    }

    match (segments.next(), segments.next()) {
        (None, None) => method == reqwest::Method::GET || method == reqwest::Method::PUT,
        (Some("activate" | "archive"), None) => method == reqwest::Method::POST,
        _ => false,
    }
}

/// Accepts only IDs generated by the Agent service.
fn is_generated_agent_id(agent_id: &str) -> bool {
    let Some(suffix) = agent_id.strip_prefix("agent-") else {
        return false;
    };

    suffix.len() == 32
        && suffix
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

/// Creates a dedicated process group for the Core process on Unix.
///
/// The PyInstaller one-file bootloader and its Python child inherit this group.
/// The desktop application remains outside it.
#[cfg(unix)]
fn configure_core_process_group(command: &mut Command) {
    use std::os::unix::process::CommandExt;

    command.process_group(0);
}

#[cfg(not(unix))]
fn configure_core_process_group(_command: &mut Command) {}

/// Resolves the Core Python project directory from the Tauri source location.
#[cfg(debug_assertions)]
fn core_project_root() -> Result<PathBuf, String> {
    let project_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../services/core");

    let project_root = project_root.canonicalize().map_err(|error| {
        format!(
            "Unable to locate Foundry Core project at {}: {error}",
            project_root.display()
        )
    })?;

    if !project_root.join("pyproject.toml").is_file() {
        return Err(format!(
            "Foundry Core project metadata was not found in {}",
            project_root.display()
        ));
    }

    Ok(project_root)
}

/// Builds the development Core command using the local Python environment.
#[cfg(debug_assertions)]
fn build_core_command(token: &str) -> Result<Command, String> {
    let project_root = core_project_root()?;

    #[cfg(windows)]
    let python_path = project_root
        .join(".venv")
        .join("Scripts")
        .join("python.exe");

    #[cfg(not(windows))]
    let python_path = project_root.join(".venv").join("bin").join("python");

    if !python_path.is_file() {
        return Err(format!(
            "Foundry Core Python environment was not found at {}. \
             Run `uv sync` from services/core first.",
            python_path.display()
        ));
    }

    let mut command = Command::new(&python_path);

    command
        .arg("-m")
        .arg("foundry_core")
        .current_dir(&project_root)
        .stdin(Stdio::null())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .env("PYTHONUNBUFFERED", "1")
        .env("FOUNDRY_APP_NAME", "AI Foundry Core")
        .env("FOUNDRY_ENVIRONMENT", "development")
        .env("FOUNDRY_HOST", CORE_HOST)
        .env("FOUNDRY_PORT", CORE_PORT.to_string())
        .env("FOUNDRY_LOG_LEVEL", "INFO")
        .env("FOUNDRY_RUNTIME_TOKEN", token);

    configure_core_process_group(&mut command);

    Ok(command)
}

/// Builds the production Core command using the bundled sidecar.
#[cfg(not(debug_assertions))]
fn build_core_command(token: &str) -> Result<Command, String> {
    let desktop_executable = std::env::current_exe()
        .map_err(|error| format!("Unable to locate the AI Foundry desktop executable: {error}"))?;

    let application_directory = desktop_executable.parent().ok_or_else(|| {
        "Unable to resolve the AI Foundry application executable directory.".to_string()
    })?;

    #[cfg(target_os = "windows")]
    let sidecar_name = "foundry-core.exe";

    #[cfg(not(target_os = "windows"))]
    let sidecar_name = "foundry-core";

    let sidecar_path = application_directory.join(sidecar_name);

    if !sidecar_path.is_file() {
        return Err(format!(
            "Bundled Foundry Core sidecar was not found at {}. \
             Rebuild the application bundle and verify externalBin configuration.",
            sidecar_path.display()
        ));
    }

    eprintln!(
        "[AI Foundry] Starting bundled Foundry Core: {}",
        sidecar_path.display()
    );

    let mut command = Command::new(&sidecar_path);

    command
        .stdin(Stdio::null())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .env("PYTHONUNBUFFERED", "1")
        .env("FOUNDRY_APP_NAME", "AI Foundry Core")
        .env("FOUNDRY_ENVIRONMENT", "production")
        .env("FOUNDRY_HOST", CORE_HOST)
        .env("FOUNDRY_PORT", CORE_PORT.to_string())
        .env("FOUNDRY_LOG_LEVEL", "INFO")
        .env("FOUNDRY_RUNTIME_TOKEN", token);

    configure_core_process_group(&mut command);

    Ok(command)
}

/// Waits for Core to accept the generated runtime token.
fn wait_until_ready(child: &mut Child, token: &str) -> Result<(), String> {
    let deadline = Instant::now() + STARTUP_TIMEOUT;

    loop {
        if let Some(status) = child
            .try_wait()
            .map_err(|error| format!("Unable to inspect Core startup process: {error}"))?
        {
            return Err(format!(
                "Core process exited before becoming ready (exit status: {status}). \
                 Check the Core startup logs."
            ));
        }

        if probe_core(token)? {
            return Ok(());
        }

        if Instant::now() >= deadline {
            return Err(format!(
                "Core did not become ready within {} seconds at \
                 http://{}:{}/api/v1/health",
                STARTUP_TIMEOUT.as_secs(),
                CORE_HOST,
                CORE_PORT
            ));
        }

        thread::sleep(STARTUP_POLL_INTERVAL);
    }
}

/// Checks the authenticated Core health endpoint.
fn probe_core(token: &str) -> Result<bool, String> {
    probe_core_at(SocketAddr::from(([127, 0, 0, 1], CORE_PORT)), token)
}

/// Performs one authenticated health request against a Core address.
fn probe_core_at(address: SocketAddr, token: &str) -> Result<bool, String> {
    let mut stream = match TcpStream::connect_timeout(&address, CONNECT_TIMEOUT) {
        Ok(stream) => stream,
        Err(error)
            if matches!(
                error.kind(),
                std::io::ErrorKind::ConnectionRefused
                    | std::io::ErrorKind::TimedOut
                    | std::io::ErrorKind::WouldBlock
            ) =>
        {
            return Ok(false);
        }
        Err(error) => {
            return Err(format!("Unable to connect to Foundry Core: {error}"));
        }
    };

    stream
        .set_read_timeout(Some(IO_TIMEOUT))
        .map_err(|error| format!("Unable to configure Core health request: {error}"))?;

    stream
        .set_write_timeout(Some(IO_TIMEOUT))
        .map_err(|error| format!("Unable to configure Core health request: {error}"))?;

    let request = format!(
        "GET /api/v1/health HTTP/1.1\r\n\
         Host: {CORE_HOST}:{CORE_PORT}\r\n\
         Authorization: Bearer {token}\r\n\
         Connection: close\r\n\
         \r\n"
    );

    if stream.write_all(request.as_bytes()).is_err() {
        return Ok(false);
    }

    let mut response = String::new();

    if stream.read_to_string(&mut response).is_err() {
        return Ok(false);
    }

    let status_line = response.lines().next().unwrap_or_default();
    let status_code = status_line.split_whitespace().nth(1).unwrap_or_default();

    match status_code {
        "200" => Ok(true),
        "401" => Err("Foundry Core rejected the generated runtime token. \
             Check the runtime authentication middleware."
            .to_string()),
        "" => Ok(false),
        other => Err(format!(
            "Foundry Core health endpoint returned unexpected HTTP status {other}"
        )),
    }
}

/// Sends a signal to the dedicated Core process group on Unix.
#[cfg(unix)]
fn signal_core_process_group(child: &Child, signal: libc::c_int) -> std::io::Result<()> {
    let process_group = libc::pid_t::try_from(child.id())
        .map_err(|_| std::io::Error::other("Core process ID is out of range"))?;

    // SAFETY: The process group was created for this child when it was spawned.
    // The desktop application is not part of this dedicated process group.
    let result = unsafe { libc::kill(-process_group, signal) };

    if result == 0 {
        Ok(())
    } else {
        Err(std::io::Error::last_os_error())
    }
}

/// Requests graceful termination of the Core process group on Unix.
#[cfg(unix)]
fn request_graceful_termination(child: &Child) -> std::io::Result<()> {
    signal_core_process_group(child, libc::SIGTERM)
}

/// Native graceful process-tree signaling is not implemented for Windows yet.
#[cfg(not(unix))]
fn request_graceful_termination(_child: &Child) -> std::io::Result<()> {
    Err(std::io::Error::new(
        std::io::ErrorKind::Unsupported,
        "Graceful process signaling is not implemented for this platform",
    ))
}

/// Waits up to the specified duration for the child process to exit.
fn wait_for_exit(child: &mut Child, timeout: Duration) -> Result<bool, String> {
    let deadline = Instant::now() + timeout;

    loop {
        match child.try_wait() {
            Ok(Some(_)) => {
                child
                    .wait()
                    .map_err(|error| format!("Unable to reap Core process: {error}"))?;

                return Ok(true);
            }
            Ok(None) => {}
            Err(error) => {
                return Err(format!(
                    "Unable to inspect Core process during shutdown: {error}"
                ));
            }
        }

        let now = Instant::now();

        if now >= deadline {
            return Ok(false);
        }

        thread::sleep(SHUTDOWN_POLL_INTERVAL.min(deadline - now));
    }
}

/// Forcefully terminates the Core process group on Unix, or the child on other platforms.
fn force_terminate(child: &mut Child) -> Result<TerminationMode, String> {
    match child.try_wait() {
        Ok(Some(_)) => {
            child
                .wait()
                .map_err(|error| format!("Unable to reap exited Core process: {error}"))?;

            return Ok(TerminationMode::AlreadyExited);
        }
        Ok(None) => {}
        Err(error) => {
            return Err(format!(
                "Unable to inspect Core before forced termination: {error}"
            ));
        }
    }

    #[cfg(unix)]
    let kill_result = signal_core_process_group(child, libc::SIGKILL);

    #[cfg(not(unix))]
    let kill_result = child.kill();

    if let Err(kill_error) = kill_result {
        match child.try_wait() {
            Ok(Some(_)) => {
                child.wait().map_err(|error| {
                    format!("Unable to reap Core process after termination: {error}")
                })?;

                return Ok(TerminationMode::AlreadyExited);
            }
            Ok(None) => {
                return Err(format!(
                    "Unable to forcefully terminate Core process: {kill_error}"
                ));
            }
            Err(wait_error) => {
                return Err(format!(
                    "Unable to terminate Core process ({kill_error}); \
                     process inspection also failed ({wait_error})"
                ));
            }
        }
    }

    child
        .wait()
        .map_err(|error| format!("Unable to reap forcefully terminated Core process: {error}"))?;

    Ok(TerminationMode::Forced)
}

/// Gracefully terminates a child with a bounded forced fallback.
fn terminate_child(
    child: &mut Child,
    graceful_timeout: Duration,
) -> Result<TerminationMode, String> {
    match child.try_wait() {
        Ok(Some(_)) => {
            child
                .wait()
                .map_err(|error| format!("Unable to reap exited Core process: {error}"))?;

            return Ok(TerminationMode::AlreadyExited);
        }
        Ok(None) => {}
        Err(error) => {
            eprintln!("[AI Foundry] Could not inspect Core before graceful shutdown: {error}");

            return force_terminate(child);
        }
    }

    match request_graceful_termination(child) {
        Ok(()) => match wait_for_exit(child, graceful_timeout) {
            Ok(true) => return Ok(TerminationMode::Graceful),
            Ok(false) => {
                eprintln!("[AI Foundry] Core did not stop within the graceful shutdown timeout.");
            }
            Err(error) => {
                eprintln!("[AI Foundry] Graceful shutdown monitoring failed: {error}");
            }
        },
        Err(error) => {
            eprintln!(
                "[AI Foundry] Graceful shutdown signal unavailable: {error}. \
                 Using forced termination."
            );
        }
    }

    force_terminate(child)
}

#[cfg(test)]
mod tests {
    use super::{
        CoreRuntimeState, CoreRuntimeStatus, generate_runtime_token,
        is_supported_agent_api_request, probe_core_at,
    };

    #[cfg(unix)]
    use super::{CoreRuntime, TerminationMode, configure_core_process_group, terminate_child};

    use std::io::{BufRead, BufReader, Write};
    use std::net::TcpListener;

    #[cfg(unix)]
    use std::process::{Child, Command, Stdio};
    #[cfg(unix)]
    use std::sync::Mutex;
    #[cfg(unix)]
    use std::thread;
    #[cfg(unix)]
    use std::time::{Duration, Instant};

    #[test]
    fn runtime_token_has_256_bits_of_hexadecimal_entropy() {
        let token = generate_runtime_token().expect("token generation should succeed");

        assert_eq!(token.len(), 64);
        assert!(token.chars().all(|character| character.is_ascii_hexdigit()));
    }

    #[test]
    fn runtime_tokens_are_unique() {
        let first = generate_runtime_token().expect("first token should be generated");
        let second = generate_runtime_token().expect("second token should be generated");

        assert_ne!(first, second);
    }

    #[test]
    fn agent_api_allowlist_accepts_supported_collection_operations() {
        assert!(is_supported_agent_api_request(
            &reqwest::Method::GET,
            "/api/v1/agents"
        ));

        assert!(is_supported_agent_api_request(
            &reqwest::Method::POST,
            "/api/v1/agents"
        ));
    }

    #[test]
    fn agent_api_allowlist_rejects_unsupported_collection_operations() {
        assert!(!is_supported_agent_api_request(
            &reqwest::Method::DELETE,
            "/api/v1/agents"
        ));

        assert!(!is_supported_agent_api_request(
            &reqwest::Method::PUT,
            "/api/v1/agents"
        ));
    }

    #[test]
    fn agent_api_allowlist_accepts_supported_resource_operations() {
        let agent_id = "agent-0123456789abcdef0123456789abcdef";

        assert!(is_supported_agent_api_request(
            &reqwest::Method::GET,
            &format!("/api/v1/agents/{agent_id}")
        ));

        assert!(is_supported_agent_api_request(
            &reqwest::Method::PUT,
            &format!("/api/v1/agents/{agent_id}")
        ));

        assert!(is_supported_agent_api_request(
            &reqwest::Method::POST,
            &format!("/api/v1/agents/{agent_id}/activate")
        ));

        assert!(is_supported_agent_api_request(
            &reqwest::Method::POST,
            &format!("/api/v1/agents/{agent_id}/archive")
        ));
    }

    #[test]
    fn agent_api_allowlist_rejects_arbitrary_paths_and_methods() {
        assert!(!is_supported_agent_api_request(
            &reqwest::Method::GET,
            "/api/v1/admin"
        ));

        assert!(!is_supported_agent_api_request(
            &reqwest::Method::DELETE,
            "/api/v1/agents/agent-0123456789abcdef0123456789abcdef"
        ));

        assert!(!is_supported_agent_api_request(
            &reqwest::Method::POST,
            "/api/v1/agents/agent-0123456789abcdef0123456789abcdef/delete"
        ));

        assert!(!is_supported_agent_api_request(
            &reqwest::Method::GET,
            "/api/v1/agents/../admin"
        ));
    }

    #[test]
    fn health_probe_accepts_authenticated_success_response() {
        let address =
            mock_core_response("HTTP/1.1 200 OK", Some("Authorization: Bearer test-token"));

        let ready = probe_core_at(address, "test-token").expect("health probe should succeed");

        assert!(ready);
    }

    #[test]
    fn health_probe_rejects_unauthorized_response() {
        let address = mock_core_response("HTTP/1.1 401 Unauthorized", None);

        let result = probe_core_at(address, "test-token");

        assert!(result.is_err());
        assert!(
            result
                .expect_err("401 must be rejected")
                .contains("rejected the generated runtime token")
        );
    }

    #[test]
    fn runtime_status_reports_running_when_process_and_api_are_healthy() {
        let status = CoreRuntimeStatus::from_checks(true, Ok(true));

        assert_eq!(status.state, CoreRuntimeState::Running);
        assert!(status.process_running);
        assert!(status.api_healthy);
    }

    #[test]
    fn runtime_status_reports_degraded_when_health_check_fails() {
        let status = CoreRuntimeStatus::from_checks(true, Ok(false));

        assert_eq!(status.state, CoreRuntimeState::Degraded);
        assert!(status.process_running);
        assert!(!status.api_healthy);
    }

    #[test]
    fn runtime_status_reports_stopped_when_process_has_exited() {
        let status = CoreRuntimeStatus::from_checks(false, Ok(false));

        assert_eq!(status.state, CoreRuntimeState::Stopped);
        assert!(!status.process_running);
        assert!(!status.api_healthy);
    }

    #[cfg(unix)]
    #[test]
    fn shutdown_uses_graceful_termination_when_child_handles_sigterm() {
        let mut child =
            spawn_shell_ready("trap 'exit 0' TERM; printf 'ready\\n'; while :; do :; done");

        let result = terminate_child(&mut child, Duration::from_secs(2))
            .expect("graceful termination should succeed");

        assert_eq!(result, TerminationMode::Graceful);
    }

    #[cfg(unix)]
    #[test]
    fn shutdown_force_terminates_child_that_ignores_sigterm() {
        let mut child = spawn_shell_ready("trap '' TERM; printf 'ready\\n'; while :; do :; done");

        let result = terminate_child(&mut child, Duration::from_millis(150))
            .expect("forced termination fallback should succeed");

        assert_eq!(result, TerminationMode::Forced);
    }

    #[cfg(unix)]
    #[test]
    fn shutdown_is_idempotent() {
        let child = spawn_shell_ready("trap 'exit 0' TERM; printf 'ready\\n'; while :; do :; done");

        let runtime = CoreRuntime {
            child: Mutex::new(Some(child)),
            token: "test-token".to_string(),
        };

        runtime.shutdown().expect("first shutdown should succeed");
        runtime.shutdown().expect("second shutdown should succeed");

        let status = runtime
            .status()
            .expect("runtime status should be available");

        assert_eq!(status.state, CoreRuntimeState::Stopped);
        assert!(!status.process_running);
        assert!(!status.api_healthy);
    }

    #[cfg(unix)]
    #[test]
    fn unexpected_process_exit_is_detected_and_reaped() {
        let child = spawn_shell("exit 0");

        let runtime = CoreRuntime {
            child: Mutex::new(Some(child)),
            token: "test-token".to_string(),
        };

        let deadline = Instant::now() + Duration::from_secs(2);

        loop {
            if !runtime
                .is_process_running()
                .expect("process inspection should succeed")
            {
                break;
            }

            assert!(
                Instant::now() < deadline,
                "child process should have exited before the deadline"
            );

            thread::sleep(Duration::from_millis(10));
        }

        let child_guard = runtime
            .child
            .lock()
            .expect("child lock should be available");
        assert!(child_guard.is_none());
    }

    #[cfg(unix)]
    fn spawn_shell(script: &str) -> Child {
        let mut command = Command::new("/bin/sh");

        command
            .arg("-c")
            .arg(script)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        configure_core_process_group(&mut command);

        command.spawn().expect("test child process should start")
    }

    #[cfg(unix)]
    fn spawn_shell_ready(script: &str) -> Child {
        let mut command = Command::new("/bin/sh");

        command
            .arg("-c")
            .arg(script)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());

        configure_core_process_group(&mut command);

        let mut child = command.spawn().expect("test child process should start");

        let stdout = child
            .stdout
            .take()
            .expect("child stdout should be available");

        let mut reader = BufReader::new(stdout);
        let mut ready = String::new();

        reader
            .read_line(&mut ready)
            .expect("child should signal readiness");

        assert_eq!(
            ready.trim(),
            "ready",
            "child should install its signal handler before shutdown"
        );

        child
    }

    fn mock_core_response(
        status_line: &'static str,
        expected_authorization: Option<&'static str>,
    ) -> std::net::SocketAddr {
        let listener = TcpListener::bind("127.0.0.1:0").expect("mock listener should bind");

        let address = listener
            .local_addr()
            .expect("mock listener should have an address");

        let _server = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().expect("request should connect");
            let reader_stream = stream
                .try_clone()
                .expect("request stream should be cloneable");

            let mut reader = BufReader::new(reader_stream);
            let mut headers = Vec::new();

            loop {
                let mut line = String::new();

                let bytes_read = reader
                    .read_line(&mut line)
                    .expect("request headers should be readable");

                if bytes_read == 0 || line == "\r\n" {
                    break;
                }

                headers.push(line);
            }

            if let Some(expected) = expected_authorization {
                assert!(
                    headers
                        .iter()
                        .any(|header| header.trim_end().eq_ignore_ascii_case(expected)),
                    "request should contain the expected authorization header"
                );
            }

            let body = r#"{"status":"ok"}"#;

            write!(
                stream,
                "{status_line}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            )
            .expect("mock response should be writable");
        });

        address
    }
}
