pub mod core_api;
pub mod core_runtime;

use core_api::{
    ChatCompletionRequest, ChatCompletionResponse, ModelListResponse, ProviderStatus,
    chat_with_ollama, get_ollama_status, list_ollama_models,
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

/// Starts a streaming inference request.
///
/// The command returns immediately. Progress and completion arrive through
/// the supplied Tauri channel.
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
///
/// Returns false when the stream has already completed or is unknown.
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

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_core_status,
            get_ollama_provider_status,
            list_ollama_models_command,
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

            if let Some(runtime) = app_handle.try_state::<CoreRuntime>()
                && let Err(error) = runtime.shutdown()
            {
                eprintln!("[AI Foundry] Core shutdown error: {error}");
            }
        }
    });
}
