pub mod agent_api;
pub mod core_api;
pub mod core_runtime;

use agent_api::{
    activate_agent, archive_agent, create_agent, get_agent, get_agent_execution,
    list_agent_execution_events, list_agents, update_agent,
};
use core_api::{
    ChatCompletionRequest, ChatCompletionResponse, ModelListResponse, ProviderStatus,
    chat_with_ollama, get_ollama_status, list_ollama_models,
};
use core_runtime::agent_execution::{
    AgentExecutionStreamMessage, AgentExecutionStreamingManager, start_agent_execution_stream,
};
use core_runtime::inference::{ChatStreamEvent, StreamingManager, start_stream};
use core_runtime::{CoreRuntime, CoreRuntimeStatus};
use tauri::ipc::Channel;
use tauri::{Manager, State};

#[tauri::command]
fn get_core_status(runtime: State<'_, CoreRuntime>) -> Result<CoreRuntimeStatus, String> {
    runtime.status()
}

#[tauri::command]
fn get_ollama_provider_status(runtime: State<'_, CoreRuntime>) -> Result<ProviderStatus, String> {
    get_ollama_status(&runtime)
}

#[tauri::command]
fn list_ollama_models_command(
    runtime: State<'_, CoreRuntime>,
) -> Result<ModelListResponse, String> {
    list_ollama_models(&runtime)
}

#[tauri::command]
async fn chat_with_ollama_command(
    runtime: State<'_, CoreRuntime>,
    request: ChatCompletionRequest,
) -> Result<ChatCompletionResponse, String> {
    chat_with_ollama(&runtime, request).await
}

/// Creates an agent definition through the authenticated Core API.
#[tauri::command]
fn create_agent_command(
    runtime: State<'_, CoreRuntime>,
    request: serde_json::Value,
) -> Result<serde_json::Value, String> {
    create_agent(runtime.inner(), request)
}

/// Lists agent definitions through the authenticated Core API.
#[tauri::command]
fn list_agents_command(
    runtime: State<'_, CoreRuntime>,
    status: Option<String>,
    limit: u32,
    offset: u32,
) -> Result<serde_json::Value, String> {
    list_agents(runtime.inner(), status.as_deref(), limit, offset)
}

/// Retrieves one agent definition.
#[tauri::command]
fn get_agent_command(
    runtime: State<'_, CoreRuntime>,
    agent_id: String,
) -> Result<serde_json::Value, String> {
    get_agent(runtime.inner(), &agent_id)
}

/// Updates one agent definition.
#[tauri::command]
fn update_agent_command(
    runtime: State<'_, CoreRuntime>,
    agent_id: String,
    request: serde_json::Value,
) -> Result<serde_json::Value, String> {
    update_agent(runtime.inner(), &agent_id, request)
}

/// Activates one agent definition.
#[tauri::command]
fn activate_agent_command(
    runtime: State<'_, CoreRuntime>,
    agent_id: String,
    expected_version: u64,
) -> Result<serde_json::Value, String> {
    activate_agent(runtime.inner(), &agent_id, expected_version)
}

/// Archives one agent definition.
#[tauri::command]
fn archive_agent_command(
    runtime: State<'_, CoreRuntime>,
    agent_id: String,
    expected_version: u64,
) -> Result<serde_json::Value, String> {
    archive_agent(runtime.inner(), &agent_id, expected_version)
}

/// Retrieves the durable status of one agent execution.
#[tauri::command]
fn get_agent_execution_command(
    runtime: State<'_, CoreRuntime>,
    execution_id: String,
) -> Result<serde_json::Value, String> {
    get_agent_execution(runtime.inner(), &execution_id)
}

/// Replays persisted events after the supplied sequence cursor.
#[tauri::command]
fn list_agent_execution_events_command(
    runtime: State<'_, CoreRuntime>,
    execution_id: String,
    after_sequence: u64,
    limit: u32,
) -> Result<serde_json::Value, String> {
    list_agent_execution_events(runtime.inner(), &execution_id, after_sequence, limit)
}

/// Starts a durable agent run. Events are delivered through the Tauri channel.
#[tauri::command]
fn stream_agent_execution_command(
    runtime: State<'_, CoreRuntime>,
    streaming: State<'_, AgentExecutionStreamingManager>,
    stream_id: String,
    agent_id: String,
    message: String,
    conversation_id: Option<String>,
    on_event: Channel<AgentExecutionStreamMessage>,
) -> Result<(), String> {
    start_agent_execution_stream(
        runtime.inner(),
        streaming.inner().clone(),
        stream_id,
        agent_id,
        message,
        conversation_id,
        on_event,
    )
}

/// Requests cancellation by closing the authenticated Core streaming request.
#[tauri::command]
fn cancel_agent_execution_stream_command(
    streaming: State<'_, AgentExecutionStreamingManager>,
    stream_id: String,
) -> Result<bool, String> {
    streaming.cancel(&stream_id)
}

/// Starts a streaming inference request.
#[tauri::command]
fn stream_ollama_chat_command(
    runtime: State<'_, CoreRuntime>,
    streaming: State<'_, StreamingManager>,
    stream_id: String,
    request: ChatCompletionRequest,
    on_event: Channel<ChatStreamEvent>,
) -> Result<(), String> {
    start_stream(
        &runtime,
        streaming.inner().clone(),
        stream_id,
        request,
        on_event,
    )
}

/// Requests cancellation of one active inference stream.
#[tauri::command]
fn cancel_ollama_stream_command(
    streaming: State<'_, StreamingManager>,
    stream_id: String,
) -> Result<bool, String> {
    streaming.cancel(&stream_id)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let runtime = CoreRuntime::start().map_err(|error| {
                eprintln!("[AI Foundry] {error}");
                std::io::Error::other(error)
            })?;

            let _ = app.manage(runtime);
            let _ = app.manage(StreamingManager::default());
            let _ = app.manage(AgentExecutionStreamingManager::default());

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_core_status,
            get_ollama_provider_status,
            list_ollama_models_command,
            create_agent_command,
            list_agents_command,
            get_agent_command,
            update_agent_command,
            activate_agent_command,
            archive_agent_command,
            get_agent_execution_command,
            list_agent_execution_events_command,
            stream_agent_execution_command,
            cancel_agent_execution_stream_command,
            chat_with_ollama_command,
            stream_ollama_chat_command,
            cancel_ollama_stream_command
        ])
        .build(tauri::generate_context!())
        .expect("error while building AI Foundry");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            if let Some(streaming) = app_handle.try_state::<StreamingManager>()
                && let Err(error) = streaming.cancel_all()
            {
                eprintln!("[AI Foundry] Stream cancellation error: {error}");
            }

            if let Some(agent_streaming) = app_handle.try_state::<AgentExecutionStreamingManager>()
                && let Err(error) = agent_streaming.cancel_all()
            {
                eprintln!("[AI Foundry] Agent execution cancellation error: {error}");
            }

            if let Some(runtime) = app_handle.try_state::<CoreRuntime>()
                && let Err(error) = runtime.shutdown()
            {
                eprintln!("[AI Foundry] Core shutdown error: {error}");
            }
        }
    });
}
