// User-triggered, single-frame read of the foreground Deadlock client top bar.
// The response is an in-memory, top-down BGRA strip, never a desktop screenshot.
#[cfg(windows)]
pub fn strip() -> Result<Vec<u8>, String> {
    use std::{mem, ptr};
    use windows_sys::Win32::{
        Foundation::RECT,
        Graphics::Gdi::*,
        UI::WindowsAndMessaging::{GetClientRect, GetForegroundWindow, GetWindowTextW},
    };
    unsafe {
        let hwnd = GetForegroundWindow();
        let mut title = [0u16; 128];
        let n = GetWindowTextW(hwnd, title.as_mut_ptr(), title.len() as i32);
        if hwnd.is_null() || String::from_utf16_lossy(&title[..n as usize]) != "Deadlock" {
            return Err("Focus Deadlock during the countdown or use a screenshot.".into());
        }
        let mut rect: RECT = mem::zeroed();
        if GetClientRect(hwnd, &mut rect) == 0 || rect.right < 640 || rect.bottom < 400 {
            return Err("Deadlock must be open and visible.".into());
        }
        let width = rect.right.min(rect.bottom * 16 / 9);
        let height = width * 70 / 960;
        let src = GetDC(hwnd);
        if src.is_null() {
            return Err("Window unavailable. Use an image instead.".into());
        }
        let dc = CreateCompatibleDC(src);
        let bitmap = CreateCompatibleBitmap(src, 960, 70);
        let mut pixels = vec![0u8; 960 * 70 * 4];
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
                    960,
                    70,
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
                info.bmiHeader.biWidth = 960;
                info.bmiHeader.biHeight = -70;
                info.bmiHeader.biPlanes = 1;
                info.bmiHeader.biBitCount = 32;
                rows = GetDIBits(
                    dc,
                    bitmap,
                    0,
                    70,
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
        if rows != 70 || GetForegroundWindow() != hwnd {
            return Err("Could not read the game HUD. Import a screenshot instead.".into());
        }
        Ok(pixels)
    }
}

#[cfg(not(windows))]
pub fn strip() -> Result<Vec<u8>, String> {
    Err("Use a screenshot on this platform.".into())
}
