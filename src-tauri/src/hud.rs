// User-triggered, single-frame read of the foreground Deadlock client.
// The response is an in-memory, top-down BGRA strip, never a desktop screenshot.
#[cfg(windows)]
pub fn strip(inventory: bool, tab: bool) -> Result<Vec<u8>, String> {
    use std::{mem, ptr};
    use windows_sys::Win32::{
        Foundation::{CloseHandle, RECT},
        Graphics::Gdi::*,
        System::Threading::{
            OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION,
        },
        UI::WindowsAndMessaging::{
            GetClientRect, GetForegroundWindow, GetWindowTextW, GetWindowThreadProcessId,
        },
    };
    unsafe {
        let hwnd = GetForegroundWindow();
        let mut title = [0u16; 128];
        let n = GetWindowTextW(hwnd, title.as_mut_ptr(), title.len() as i32);
        if hwnd.is_null() || String::from_utf16_lossy(&title[..n as usize]) != "Deadlock" {
            return Err("Focus Deadlock during the countdown or use a screenshot.".into());
        }
        // Query only the executable path. No game memory access.
        let mut pid = 0;
        GetWindowThreadProcessId(hwnd, &mut pid);
        let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if handle.is_null() {
            return Err("Cannot verify Deadlock.".into());
        }
        let mut path = [0u16; 1024];
        let mut length = path.len() as u32;
        let ok = QueryFullProcessImageNameW(handle, 0, path.as_mut_ptr(), &mut length);
        CloseHandle(handle);
        if ok == 0
            || !String::from_utf16_lossy(&path[..length as usize])
                .to_lowercase()
                .ends_with(r"\game\bin\win64\deadlock.exe")
        {
            return Err("Only the Deadlock game window can be scanned.".into());
        }
        let (out_w, out_h) = if tab {
            (1920, 576)
        } else if inventory {
            (1280, 720)
        } else {
            (960, 70)
        };
        let mut rect: RECT = mem::zeroed();
        if GetClientRect(hwnd, &mut rect) == 0 || rect.right < 640 || rect.bottom < 400 {
            return Err("Deadlock must be open and visible.".into());
        }
        let width = if inventory {
            rect.right
        } else {
            rect.right.min(rect.bottom * 16 / 9)
        };
        let height = if inventory {
            rect.bottom
        } else {
            width * out_h / out_w
        };
        let src = GetDC(hwnd);
        if src.is_null() {
            return Err("Window unavailable. Use an image instead.".into());
        }
        let dc = CreateCompatibleDC(src);
        let bitmap = CreateCompatibleBitmap(src, out_w, out_h);
        let mut pixels = vec![0u8; (out_w * out_h * 4) as usize];
        let mut rows = 0;
        if !dc.is_null() && !bitmap.is_null() {
            let old = SelectObject(dc, bitmap);
            SetStretchBltMode(dc, HALFTONE);
            SetBrushOrgEx(dc, 0, 0, ptr::null_mut());
            let ok = GetForegroundWindow() == hwnd
                && StretchBlt(
                    dc,
                    0,
                    0,
                    out_w,
                    out_h,
                    src,
                    (rect.right - width) / 2,
                    0,
                    width,
                    height,
                    SRCCOPY,
                ) != 0;
            SelectObject(dc, old);
            if ok {
                let mut info: BITMAPINFO = mem::zeroed();
                info.bmiHeader.biSize = mem::size_of::<BITMAPINFOHEADER>() as u32;
                info.bmiHeader.biWidth = out_w;
                info.bmiHeader.biHeight = -out_h;
                info.bmiHeader.biPlanes = 1;
                info.bmiHeader.biBitCount = 32;
                rows = GetDIBits(
                    dc,
                    bitmap,
                    0,
                    out_h as u32,
                    pixels.as_mut_ptr().cast(),
                    &mut info,
                    DIB_RGB_COLORS,
                );
            }
        }
        if !bitmap.is_null() {
            DeleteObject(bitmap);
        }
        if !dc.is_null() {
            DeleteDC(dc);
        }
        ReleaseDC(hwnd, src);
        if rows != out_h || (tab && !super::tab::held()) || GetForegroundWindow() != hwnd {
            return Err("Could not read the game HUD. Import a screenshot instead.".into());
        }
        if pixels
            .chunks_exact(4)
            .step_by(23)
            .all(|p| p[..3].iter().all(|&c| c < 12))
        {
            return Err("Deadlock returned a black frame. Try borderless windowed mode.".into());
        }
        Ok(pixels)
    }
}

#[cfg(not(windows))]
pub fn strip(inventory: bool, tab: bool) -> Result<Vec<u8>, String> {
    Err("Use a screenshot on this platform.".into())
}
