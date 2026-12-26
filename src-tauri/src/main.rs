#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    net::TcpListener,
    process::{Child, Command, Stdio},
    sync::Mutex,
};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};

struct BackendProcess {
    child: Mutex<Child>,
    port: u16,
}

fn available_port() -> Result<u16, String> {
    let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|error| error.to_string())?;
    listener.local_addr().map(|address| address.port()).map_err(|error| error.to_string())
}

fn backend_command(app: &tauri::App, port: u16, data_dir: &std::path::Path) -> Result<Command, String> {
    let configured = std::env::var_os("DEADLOCK_BACKEND_EXE").map(std::path::PathBuf::from);
    let bundled = app.path().resource_dir().map_err(|error| error.to_string())?
        .join("backend-dist")
        .join("deadlock-backend")
        .join("deadlock-backend.exe");
    let mut command = if let Some(path) = configured.filter(|path| path.exists()) {
        Command::new(path)
    } else if bundled.exists() {
        Command::new(bundled)
    } else {
        // Developer convenience only. Release builds ship the PyInstaller binary.
        let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap().to_path_buf();
        let mut command = Command::new("python");
        command.arg(repo.join("run.py"));
        command
    };
    command
        .env("DEADLOCK_HOST", "127.0.0.1")
        .env("DEADLOCK_PORT", port.to_string())
        .env("DEADLOCK_DATA_DIR", data_dir)
        .env("DEADLOCK_NO_BROWSER", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    Ok(command)
}

#[tauri::command]
fn backend_port(state: tauri::State<'_, BackendProcess>) -> u16 {
    state.port
}

#[tauri::command]
fn backend_running(state: tauri::State<'_, BackendProcess>) -> Result<bool, String> {
    let mut child = state.child.lock().map_err(|_| "backend lock poisoned".to_string())?;
    Ok(child.try_wait().map_err(|error| error.to_string())?.is_none())
}

#[tauri::command]
fn focus_main(app: tauri::AppHandle) -> Result<(), String> {
    let window = app.get_webview_window("main").ok_or("main window is unavailable")?;
    window.unminimize().map_err(|error| error.to_string())?;
    window.show().map_err(|error| error.to_string())?;
    window.set_focus().map_err(|error| error.to_string())
}

#[tauri::command]
fn open_latest_release() -> Result<(), String> {
    use std::os::windows::process::CommandExt;
    Command::new("cmd")
        .args(["/C", "start", "", "https://github.com/kaero77/deadlock-counterbuy/releases/latest"])
        .creation_flags(0x08000000)
        .spawn()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn toggle_overlay(app: tauri::AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("overlay") {
        if window.is_visible().map_err(|error| error.to_string())? {
            return window.hide().map_err(|error| error.to_string());
        }
        window.show().map_err(|error| error.to_string())?;
        return window.set_focus().map_err(|error| error.to_string());
    }
    WebviewWindowBuilder::new(&app, "overlay", WebviewUrl::App("overlay.html".into()))
        .title("Deadlock Counterbuy Overlay")
        .inner_size(400.0, 270.0)
        .min_inner_size(320.0, 210.0)
        .resizable(true)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .build()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![backend_port, backend_running, focus_main, open_latest_release, toggle_overlay])
        .setup(|app| {
            let port = available_port().map_err(std::io::Error::other)?;
            let data_dir = app.path().app_local_data_dir()?;
            std::fs::create_dir_all(&data_dir)?;
            let child = backend_command(app, port, &data_dir)
                .map_err(std::io::Error::other)?
                .spawn()?;
            app.manage(BackendProcess { child: Mutex::new(child), port });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build Deadlock Counterbuy")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app.try_state::<BackendProcess>() {
                    if let Ok(mut child) = state.child.lock() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        });
}
