//! One shot per Tab hold. Windows wakes the message loop on keyboard input.
//! Never retrieve raw keystrokes. Query only Tab and the shortcut modifiers.
use std::{ptr::null_mut, sync::Mutex, thread};
use tauri::Emitter;
use windows_sys::Win32::{
    Foundation::HWND,
    UI::{
        Input::{
            KeyboardAndMouse::*, RegisterRawInputDevices, RAWINPUTDEVICE, RIDEV_INPUTSINK,
            RIDEV_REMOVE,
        },
        WindowsAndMessaging::*,
    },
};

static WATCH: Mutex<Option<(usize, thread::JoinHandle<()>)>> = Mutex::new(None);

pub fn held() -> bool {
    unsafe {
        GetAsyncKeyState(VK_TAB as i32) < 0
            && [VK_MENU, VK_CONTROL, VK_LWIN, VK_RWIN]
                .iter()
                .all(|k| GetAsyncKeyState(*k as i32) >= 0)
    }
}

unsafe fn register(hwnd: HWND) -> bool {
    let device = RAWINPUTDEVICE {
        usUsagePage: 1,
        usUsage: 6,
        dwFlags: if hwnd.is_null() {
            RIDEV_REMOVE
        } else {
            RIDEV_INPUTSINK
        },
        hwndTarget: hwnd,
    };
    RegisterRawInputDevices(&device, 1, size_of::<RAWINPUTDEVICE>() as u32) != 0
}

#[tauri::command]
pub async fn watch_tab(window: tauri::WebviewWindow, enabled: bool) -> Result<(), String> {
    if window.label() != "main" {
        return Err("Use the companion.".into());
    }
    let mut watch = WATCH.lock().map_err(|_| "Restart Counterbuy.")?;
    if !enabled {
        if let Some((handle, worker)) = watch.take() {
            unsafe {
                PostMessageW(handle as HWND, WM_APP, 0, 0);
            }
            let _ = worker.join();
        }
    } else if watch.is_none() {
        let (send, recv) = std::sync::mpsc::channel();
        let worker = thread::spawn(move || unsafe {
            // A message-only window has no visible UI and no polling timer.
            let class: Vec<u16> = "STATIC\0".encode_utf16().collect();
            let hwnd = CreateWindowExW(
                0,
                class.as_ptr(),
                std::ptr::null(),
                0,
                0,
                0,
                0,
                0,
                HWND_MESSAGE,
                null_mut(),
                null_mut(),
                std::ptr::null(),
            );
            if hwnd.is_null() || !register(hwnd) {
                if !hwnd.is_null() {
                    DestroyWindow(hwnd);
                }
                return;
            }
            let _ = send.send(hwnd as usize);
            let mut down = false;
            let mut msg: MSG = std::mem::zeroed();
            while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
                match msg.message {
                    WM_APP => break,
                    WM_INPUT => {
                        let pressed = held();
                        if pressed && !down {
                            let mut title = [0u16; 64];
                            let n = GetWindowTextW(GetForegroundWindow(), title.as_mut_ptr(), 64);
                            if String::from_utf16_lossy(&title[..n as usize]) == "Deadlock" {
                                SetTimer(hwnd, 1, 350, None);
                            }
                        } else if !pressed && down {
                            KillTimer(hwnd, 1);
                        }
                        down = pressed;
                    }
                    WM_TIMER if msg.wParam == 1 => {
                        KillTimer(hwnd, 1);
                        if down && held() {
                            let _ = window.emit("scoreboard-ready", ());
                        }
                    }
                    _ => {}
                }
                DispatchMessageW(&msg);
            }
            register(null_mut());
            DestroyWindow(hwnd);
        });
        let hwnd = recv
            .recv()
            .map_err(|_| "Windows could not enable Tab detection.")?;
        *watch = Some((hwnd, worker));
    }
    Ok(())
}

#[tauri::command]
pub fn read_tab(window: tauri::WebviewWindow) -> Result<tauri::ipc::Response, String> {
    if window.label() != "main"
        || !held()
        || WATCH.lock().map_err(|_| "Restart Counterbuy.")?.is_none()
    {
        return Err("Hold Tab for a full second in Deadlock.".into());
    }
    super::hud::strip(false, true).map(tauri::ipc::Response::new)
}
