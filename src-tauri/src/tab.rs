//! Observe completed Steam screenshots only. No keyboard, capture or game APIs.
use std::{
    fs,
    io::Read,
    os::windows::ffi::OsStrExt,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
    thread,
    time::SystemTime,
};
use tauri::Emitter;
use windows_sys::Win32::{
    Foundation::{CloseHandle, HANDLE, INVALID_HANDLE_VALUE},
    Storage::FileSystem::*,
    System::Threading::*,
};

type Pending = Arc<Mutex<Option<Vec<u8>>>>;
struct Watch {
    stop: usize,
    worker: Option<thread::JoinHandle<()>>,
    image: Pending,
}
static WATCH: Mutex<Option<Watch>> = Mutex::new(None);

impl Drop for Watch {
    fn drop(&mut self) {
        unsafe {
            SetEvent(self.stop as HANDLE);
        }
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
        unsafe {
            CloseHandle(self.stop as HANDLE);
        }
    }
}

fn folder() -> Option<PathBuf> {
    use winreg::{enums::HKEY_CURRENT_USER, RegKey};
    let steam: String = RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey(r"Software\Valve\Steam")
        .ok()?
        .get_value("SteamPath")
        .ok()?;
    let base = PathBuf::from(steam)
        .join("userdata")
        .join(super::steam_account()?.to_string());
    if !base.is_absolute() || base.to_string_lossy().starts_with(r"\\") || !base.is_dir() {
        return None;
    }
    Some(base.join("760/remote/1422450/screenshots"))
}

// Watch the nearest parent until Steam creates the first screenshot directory.
fn subscribe(target: &Path) -> Result<(HANDLE, PathBuf), String> {
    let parent = target
        .ancestors()
        .take(5)
        .find(|p| p.is_dir())
        .ok_or("Steam folder unavailable.")?;
    let wide: Vec<u16> = parent.as_os_str().encode_wide().chain([0]).collect();
    let flags = if parent == target {
        FILE_NOTIFY_CHANGE_FILE_NAME | FILE_NOTIFY_CHANGE_LAST_WRITE | FILE_NOTIFY_CHANGE_SIZE
    } else {
        FILE_NOTIFY_CHANGE_DIR_NAME
    };
    let handle = unsafe { FindFirstChangeNotificationW(wide.as_ptr(), 0, flags) };
    if handle == INVALID_HANDLE_VALUE {
        return Err("Cannot watch Steam screenshots. Import a scoreboard instead.".into());
    }
    Ok((handle, parent.to_owned()))
}

fn newest(target: &Path, since: SystemTime) -> Option<(SystemTime, PathBuf)> {
    fs::read_dir(target)
        .ok()?
        .flatten()
        .filter_map(|entry| {
            let path = entry.path();
            if !matches!(
                path.extension()?.to_str()?.to_ascii_lowercase().as_str(),
                "jpg" | "jpeg" | "png"
            ) {
                return None;
            }
            let meta = entry.metadata().ok()?;
            let modified = meta.modified().ok()?;
            (meta.is_file() && !meta.is_symlink() && modified > since && meta.len() <= 24_000_000)
                .then_some((modified, path))
        })
        .max()
}

fn complete(path: &Path) -> Option<Vec<u8>> {
    let mut bytes = Vec::new();
    fs::File::open(path)
        .ok()?
        .take(24_000_001)
        .read_to_end(&mut bytes)
        .ok()?;
    let jpeg = bytes.starts_with(&[255, 216]) && bytes.ends_with(&[255, 217]);
    let png = bytes.starts_with(b"\x89PNG\r\n\x1a\n") && bytes.ends_with(b"IEND\xaeB\x60\x82");
    (bytes.len() <= 24_000_000 && (jpeg || png)).then_some(bytes)
}

fn start(target: PathBuf, notify: impl Fn() + Send + 'static) -> Result<Watch, String> {
    let mut since = SystemTime::now();
    let (handle, mut parent) = subscribe(&target)?;
    let stop = unsafe { CreateEventW(std::ptr::null(), 1, 0, std::ptr::null()) };
    if stop.is_null() {
        unsafe {
            FindCloseChangeNotification(handle);
        }
        return Err("Cannot start screenshot watcher.".into());
    }
    let image: Pending = Arc::default();
    let pending = image.clone();
    let stop = stop as usize;
    let initial = handle as usize;
    let worker = thread::spawn(move || unsafe {
        let stop = stop as HANDLE;
        let mut handle = initial as HANDLE;
        loop {
            if parent != target
                && target.ancestors().take(5).find(|p| p.is_dir()) != Some(parent.as_path())
            {
                let Ok((next, path)) = subscribe(&target) else {
                    break;
                };
                FindCloseChangeNotification(handle);
                handle = next;
                parent = path;
                continue;
            }
            if parent == target {
                if let Some((stamp, path)) = newest(&target, since) {
                    for _ in 0..8 {
                        if WaitForSingleObject(stop, 80) != 258 {
                            break;
                        }
                        if let Some(bytes) = complete(&path) {
                            since = stamp;
                            if let Ok(mut lock) = pending.lock() {
                                *lock = Some(bytes);
                            }
                            notify();
                            break;
                        }
                    }
                }
            }
            if WaitForMultipleObjects(2, [stop, handle].as_ptr(), 0, INFINITE) != 1
                || FindNextChangeNotification(handle) == 0
            {
                break;
            }
        }
        FindCloseChangeNotification(handle);
    });
    Ok(Watch {
        stop,
        worker: Some(worker),
        image,
    })
}

#[tauri::command]
pub async fn watch_steam(window: tauri::WebviewWindow, enabled: bool) -> Result<(), String> {
    if window.label() != "main" {
        return Err("Use the companion.".into());
    }
    let mut watch = WATCH.lock().map_err(|_| "Restart Counterbuy.")?;
    *watch = None;
    if enabled {
        let target = folder().ok_or("Sign into Steam or import a scoreboard image.")?;
        *watch = Some(start(target, move || {
            let _ = window.emit("scoreboard-ready", ());
        })?);
    }
    Ok(())
}

#[tauri::command]
pub fn read_screenshot(window: tauri::WebviewWindow) -> Result<tauri::ipc::Response, String> {
    if window.label() != "main" {
        return Err("Use the companion.".into());
    }
    WATCH
        .lock()
        .ok()
        .and_then(|watch| watch.as_ref()?.image.lock().ok()?.take())
        .map(tauri::ipc::Response::new)
        .ok_or_else(|| "No new Steam screenshot.".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_new_complete_screenshots() {
        let root = std::env::temp_dir().join(format!("counterbuy-watch-{}", std::process::id()));
        let target = root.join("760/remote/1422450/screenshots");
        fs::create_dir_all(&root).unwrap();
        let (tx, rx) = std::sync::mpsc::channel();
        let watch = start(target.clone(), move || {
            let _ = tx.send(());
        })
        .unwrap();
        fs::create_dir_all(&target).unwrap();
        let path = target.join("fixture.jpg");
        fs::write(&path, [255, 216, 1]).unwrap();
        assert!(rx
            .recv_timeout(std::time::Duration::from_millis(180))
            .is_err());
        fs::write(&path, [255, 216, 1, 255, 217]).unwrap();
        rx.recv_timeout(std::time::Duration::from_secs(3)).unwrap();
        assert_eq!(watch.image.lock().unwrap().take().unwrap().len(), 5);
        drop(watch);
        fs::remove_file(path).unwrap();
        for p in target.ancestors().take(5) {
            fs::remove_dir(p).unwrap();
        }
    }
}
