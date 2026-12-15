pub mod core_runtime;

use core_runtime::{CoreRuntime, CoreRuntimeStatus};
use tauri::{Manager, State};

#[tauri::command]
fn get_core_status(runtime: State<'_, CoreRuntime>) -> Result<CoreRuntimeStatus, String> {
    runtime.status()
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

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_core_status])
        .build(tauri::generate_context!())
        .expect("error while building AI Foundry");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::Exit)
            && let Some(runtime) = app_handle.try_state::<CoreRuntime>()
            && let Err(error) = runtime.shutdown()
        {
            eprintln!("[AI Foundry] Core shutdown error: {error}");
        }
    });
}
