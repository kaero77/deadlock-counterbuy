"""Watch Steam's Deadlock launch flag without inspecting game memory."""
import asyncio
import sys
from contextlib import contextmanager
from threading import Thread

BUILD_CHANGED = object()


@contextmanager
def watch_deadlock(on_change, path=r"Software\Valve\Steam\Apps\1422450"):
    """Report True/False or None if unavailable. Callbacks run on the event loop."""
    if sys.platform != "win32":
        on_change(None)
        yield
        return

    import _overlapped
    import _winapi
    import ctypes
    import winreg
    from contextlib import ExitStack
    from ctypes import wintypes

    loop = asyncio.get_running_loop()
    notify = ctypes.windll.advapi32.RegNotifyChangeKeyValue
    notify.argtypes = [wintypes.HKEY, wintypes.BOOL, wintypes.DWORD,
                       wintypes.HANDLE, wintypes.BOOL]
    notify.restype = wintypes.LONG
    with ExitStack() as resources:
        try:
            def event():
                handle = _overlapped.CreateEvent(None, False, False, None)
                resources.callback(_winapi.CloseHandle, handle)
                return handle

            stop, changed = event(), event()
            key = resources.enter_context(winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0,
                                                        winreg.KEY_QUERY_VALUE | winreg.KEY_NOTIFY))
        except OSError:
            on_change(None)
            yield
            return

        # Share the existing blocking Steam wait. No polling or extra thread.
        handles = [stop, changed]
        if getattr(sys, "frozen", False):
            from .patches import steam_manifest, installed_build
            manifest = steam_manifest()
            if manifest:
                kernel = ctypes.windll.kernel32
                first = kernel.FindFirstChangeNotificationW
                first.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
                first.restype = wintypes.HANDLE
                advance = kernel.FindNextChangeNotification
                close = kernel.FindCloseChangeNotification
                advance.argtypes = close.argtypes = [wintypes.HANDLE]
                handle = first(str(manifest.parent), False, 0x11)  # name or last write
                if handle and handle != wintypes.HANDLE(-1).value:
                    resources.callback(close, handle)
                    handles.append(handle)

        def listen():
            build = installed_build(manifest) if len(handles) == 3 else None
            try:
                while True:
                    # Register before reading to avoid missing a launch during startup.
                    if notify(int(key), False, 4, changed, True):  # REG_NOTIFY_CHANGE_LAST_SET
                        break
                    try:
                        value, kind = winreg.QueryValueEx(key, "Running")
                        running = bool(value) if kind == winreg.REG_DWORD else None
                    except FileNotFoundError:
                        running = None
                    loop.call_soon_threadsafe(on_change, running)
                    while True:
                        event_id = _winapi.WaitForMultipleObjects(handles, False, _winapi.INFINITE)
                        if event_id == 0:
                            return
                        if event_id == 1:
                            break
                        if not advance(handle):
                            handles.pop()
                            continue
                        current = installed_build(manifest)
                        if current and current != build:
                            build = current
                            loop.call_soon_threadsafe(on_change, BUILD_CHANGED)
            except OSError:
                pass
            loop.call_soon_threadsafe(on_change, None)

        thread = Thread(target=listen, name="Steam launch notifications", daemon=True)
        thread.start()
        try:
            yield
        finally:
            _overlapped.SetEvent(stop)
            thread.join()
