"""Watch Steam's Deadlock launch flag without inspecting game memory."""
import asyncio
import sys
from contextlib import contextmanager
from threading import Thread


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

        def listen():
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
                    if _winapi.WaitForMultipleObjects([stop, changed], False, _winapi.INFINITE) == 0:
                        return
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
