#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(windows)]
mod tab;

use std::{
    net::TcpListener,
    process::{Child, Command, Stdio},
    sync::Mutex,
};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_updater::UpdaterExt;

struct BackendProcess {
    child: Mutex<Child>,
    port: u16,
}

fn available_port() -> Result<u16, String> {
    let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|error| error.to_string())?;
    listener
        .local_addr()
        .map(|address| address.port())
        .map_err(|error| error.to_string())
}

fn backend_command(
    app: &tauri::App,
    port: u16,
    data_dir: &std::path::Path,
) -> Result<Command, String> {
    let configured = std::env::var_os("DEADLOCK_BACKEND_EXE").map(std::path::PathBuf::from);
    let bundled = app
        .path()
        .resource_dir()
        .map_err(|error| error.to_string())?
        .join("backend-dist")
        .join("deadlock-backend")
        .join("deadlock-backend.exe");
    let mut command = if let Some(path) = configured.filter(|path| path.exists()) {
        Command::new(path)
    } else if bundled.exists() {
        Command::new(bundled)
    } else {
        // Developer convenience only. Release builds ship the PyInstaller binary.
        let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .unwrap()
            .to_path_buf();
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
    let mut child = state
        .child
        .lock()
        .map_err(|_| "backend lock poisoned".to_string())?;
    Ok(child
        .try_wait()
        .map_err(|error| error.to_string())?
        .is_none())
}

#[tauri::command]
fn focus_main(app: tauri::AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or("main window is unavailable")?;
    window.unminimize().map_err(|error| error.to_string())?;
    window.show().map_err(|error| error.to_string())?;
    window.set_focus().map_err(|error| error.to_string())
}

fn stop_backend(app: &tauri::AppHandle) {
    if let Some(state) = app.try_state::<BackendProcess>() {
        if let Ok(mut child) = state.child.lock() {
            if child.try_wait().ok().flatten().is_none() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

#[tauri::command]
async fn desktop_update(
    app: tauri::AppHandle,
    install: Option<String>,
) -> Result<Option<(String, String)>, String> {
    let handle = app.clone();
    let updater = app
        .updater_builder()
        .timeout(std::time::Duration::from_secs(20))
        .on_before_exit(move || {
            stop_backend(&handle);
            handle.cleanup_before_exit();
        })
        .build()
        .map_err(|e| e.to_string())?;
    let Some(mut update) = updater.check().await.map_err(|e| e.to_string())? else {
        return Ok(None);
    };
    if let Some(version) = install {
        if version != update.version {
            return Err("The release changed. Check for updates again.".into());
        }
        let expected = format!("https://github.com/kaero77/deadlock-counterbuy/releases/download/v{0}/Deadlock.Counterbuy_{0}_x64-setup.exe", version);
        if update.download_url.as_str() != expected {
            return Err("Unexpected installer URL.".into());
        }
        update.timeout = Some(std::time::Duration::from_secs(300));
        let bytes = update
            .download(|_, _| {}, || {})
            .await
            .map_err(|e| e.to_string())?;
        update
            .install(bytes)
            .map_err(|e| format!("Installer failed. Reopen Counterbuy. {e}"))?;
    }
    Ok(Some((update.version, update.body.unwrap_or_default())))
}

fn remember_overlay(window: &tauri::WebviewWindow) {
    if let (Ok(dir), Ok(pos), Ok(size)) = (
        window.path().app_local_data_dir(),
        window.outer_position(),
        window.inner_size(),
    ) {
        if size.width > 0 && size.height > 0 {
            let bounds = serde_json::json!([pos.x, pos.y, size.width, size.height]);
            let _ = std::fs::write(dir.join("overlay.json"), bounds.to_string());
        }
    }
}

fn restore_overlay(window: &tauri::WebviewWindow) {
    let Ok(dir) = window.path().app_local_data_dir() else {
        return;
    };
    let Ok(raw) = std::fs::read(dir.join("overlay.json")) else {
        return;
    };
    let Ok((x, y, w, h)) = serde_json::from_slice::<(i32, i32, u32, u32)>(&raw) else {
        return;
    };
    let Ok(monitors) = window.available_monitors() else {
        return;
    };
    for monitor in monitors {
        let pos = monitor.position();
        let size = monitor.size();
        if x >= pos.x
            && y >= pos.y
            && w > 0
            && h > 0
            && i64::from(x) + i64::from(w) <= i64::from(pos.x) + i64::from(size.width)
            && i64::from(y) + i64::from(h) <= i64::from(pos.y) + i64::from(size.height)
        {
            let _ = window.set_size(tauri::PhysicalSize::new(w, h));
            let _ = window.set_position(tauri::PhysicalPosition::new(x, y));
            break;
        }
    }
}

#[tauri::command]
fn overlay_passthrough(app: tauri::AppHandle, enabled: bool) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("overlay") {
        window
            .set_ignore_cursor_events(enabled)
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn launch_logged() -> Result<(), String> {
    #[cfg(windows)]
    {
        use winreg::{enums::HKEY_CURRENT_USER, RegKey};
        let steam = RegKey::predef(HKEY_CURRENT_USER);
        if steam
            .open_subkey(r"Software\Valve\Steam\Apps\1422450")
            .and_then(|k| k.get_value::<u32, _>("Running"))
            .unwrap_or(0)
            != 0
        {
            return Err("Exit Deadlock before using the logging launcher.".into());
        }
        let path: String = steam
            .open_subkey(r"Software\Valve\Steam")
            .and_then(|k| k.get_value("SteamExe"))
            .map_err(|_| "Steam installation not found.")?;
        let exe = std::path::PathBuf::from(path);
        if !exe.is_absolute()
            || !exe
                .file_name()
                .is_some_and(|s| s.eq_ignore_ascii_case("steam.exe"))
        {
            return Err("Steam executable unavailable.".into());
        }
        Command::new(exe)
            .args(["-applaunch", "1422450", "-condebug"])
            .spawn()
            .map_err(|_| "Could not launch Steam.")?;
        Ok(())
    }
    #[cfg(not(windows))]
    Err("Steam launcher requires Windows.".into())
}

#[tauri::command]
fn steam_account() -> Option<u32> {
    #[cfg(windows)]
    {
        use winreg::{enums::HKEY_CURRENT_USER, RegKey};
        let key = RegKey::predef(HKEY_CURRENT_USER)
            .open_subkey(r"Software\Valve\Steam\ActiveProcess")
            .ok()?;
        key.get_value::<u32, _>("ActiveUser")
            .ok()
            .filter(|id| *id != 0)
    }
    #[cfg(not(windows))]
    None
}

// Windows WebView2 creation must not block the UI thread.
#[tauri::command]
async fn toggle_overlay(app: tauri::AppHandle, passthrough: Option<bool>) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("overlay") {
        // Release the unused renderer and its socket when the overlay closes.
        remember_overlay(&window);
        return window.destroy().map_err(|error| error.to_string());
    }
    let overlay =
        WebviewWindowBuilder::new(&app, "overlay", WebviewUrl::App("overlay.html".into()))
            .title("Deadlock Counterbuy Overlay")
            .visible(false)
            .focused(false)
            .inner_size(400.0, 330.0)
            .min_inner_size(320.0, 210.0)
            .resizable(true)
            .decorations(false)
            .transparent(true)
            .always_on_top(true)
            .build()
            .map_err(|error| error.to_string())?;
    #[cfg(windows)]
    set_taskbar_icon(&overlay);
    restore_overlay(&overlay);
    overlay_passthrough(app, passthrough.unwrap_or(false))?;
    // A hidden WebView can defer its load event after the host was minimized.
    overlay.show().map_err(|error| error.to_string())
}

// Older WebView2 runtimes may not implement the memory target interface.
#[tauri::command]
fn memory_mode(window: tauri::WebviewWindow, low: bool) -> Result<(), String> {
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        ICoreWebView2_19, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW,
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
    };
    use windows_core::Interface;
    window
        .with_webview(move |view| unsafe {
            if let Ok(web) = view
                .controller()
                .CoreWebView2()
                .and_then(|w| w.cast::<ICoreWebView2_19>())
            {
                let _ = web.SetMemoryUsageTargetLevel(if low {
                    COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW
                } else {
                    COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL
                });
            }
        })
        .map_err(|err| err.to_string())
}

#[cfg(windows)]
fn set_taskbar_icon(window: &tauri::WebviewWindow) {
    use windows_sys::Win32::{
        System::LibraryLoader::GetModuleHandleW,
        UI::WindowsAndMessaging::{
            LoadImageW, SendMessageW, ICON_BIG, IDI_APPLICATION, IMAGE_ICON, LR_DEFAULTSIZE,
            LR_SHARED, WM_SETICON,
        },
    };
    let Ok(hwnd) = window.hwnd() else { return };
    // Tauri supplies ICON_SMALL. Windows also requests ICON_BIG for the taskbar.
    // Resource 32512 belongs to our executable. Windows owns the shared handle.
    unsafe {
        let module = GetModuleHandleW(std::ptr::null());
        if module.is_null() {
            return;
        }
        let icon = LoadImageW(
            module,
            IDI_APPLICATION,
            IMAGE_ICON,
            0,
            0,
            LR_DEFAULTSIZE | LR_SHARED,
        );
        if !icon.is_null() {
            SendMessageW(hwnd.0, WM_SETICON, ICON_BIG as usize, icon as isize);
        }
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            let _ = focus_main(app.clone());
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .on_window_event(|window, event| {
            if window.label() == "main"
                && matches!(event, tauri::WindowEvent::CloseRequested { .. })
            {
                if let Some(overlay) = window.app_handle().get_webview_window("overlay") {
                    remember_overlay(&overlay);
                }
                window.app_handle().exit(0);
            }
        })
        .invoke_handler(tauri::generate_handler![
            memory_mode,
            backend_port,
            backend_running,
            focus_main,
            desktop_update,
            tab::watch_steam,
            tab::read_screenshot,
            steam_account,
            launch_logged,
            overlay_passthrough,
            toggle_overlay
        ])
        .setup(|app| {
            #[cfg(windows)]
            if let Some(main) = app.get_webview_window("main") {
                set_taskbar_icon(&main);
            }
            let port = available_port().map_err(std::io::Error::other)?;
            let data_dir = app.path().app_local_data_dir()?;
            std::fs::create_dir_all(&data_dir)?;
            let child = backend_command(app, port, &data_dir)
                .map_err(std::io::Error::other)?
                .spawn()?;
            app.manage(BackendProcess {
                child: Mutex::new(child),
                port,
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build Deadlock Counterbuy")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                stop_backend(app);
            }
        });
}
