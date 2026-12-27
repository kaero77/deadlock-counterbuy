"""Read new Deadlock lobby announcements only. No log lines leave this module."""
import asyncio
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Thread


LOBBY = re.compile(rb"\bLobby\s+\d{1,20}\s+for\s+Match\s+([1-9]\d{0,14})\s+created\b", re.I)


def game_log():
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        libraries = [steam]
        vdf = steam / "steamapps/libraryfolders.vdf"
        if vdf.exists():
            paths = re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf8", errors="ignore"))
            libraries.extend(Path(p.replace("\\\\", "\\")) for p in paths)
        for library in libraries:
            if not library.is_absolute() or str(library).startswith("\\\\"):
                continue
            folder = library / "steamapps/common/Deadlock/game/citadel"
            if folder.is_dir():
                return folder / "console.log"
    except OSError:
        pass
    return None


class LobbyTail:
    def __init__(self, path):
        self.path = path
        self.partial = b""
        self.last = None
        try:
            info = path.stat()
            self.identity, self.position = info.st_ino, info.st_size
        except FileNotFoundError:
            self.identity, self.position = None, 0

    def read(self, on_lineup=None):
        try:
            info = self.path.stat()
        except FileNotFoundError:
            self.identity, self.position, self.partial = None, 0, b""
            return None
        if info.st_ino != self.identity or info.st_size < self.position:
            self.identity, self.position, self.partial = info.st_ino, 0, b""
        if info.st_size == self.position:
            return None
        with self.path.open("rb") as f:
            f.seek(self.position)
            result = None
            while self.position < info.st_size:
                block = f.read(min(65536, info.st_size - self.position))
                if not block:
                    break
                self.position += len(block)
                lines = (self.partial + block).split(b"\n")
                self.partial = lines.pop()[-512:]
                for line in lines:
                    if on_lineup and b"[BuyPlan] " in line:
                        from .local_game import buy_plan_event
                        team = buy_plan_event(line)
                        if team is not None:
                            on_lineup(team)
                    match = LOBBY.search(line)
                    if not match:
                        continue
                    prefix = line[:match.start()].lower()
                    if b"chat" in prefix or b"say" in prefix or b"for match" in prefix:
                        continue
                    value = int(match[1])
                    if self.last != value:
                        if on_lineup:
                            on_lineup(())
                        result = self.last = value
            return result


@contextmanager
def watch_log(on_match, path=None, on_lineup=None):
    """Wait for Windows directory notifications while discovery is enabled."""
    path = path or game_log()
    if not path or sys.platform != "win32":
        yield False
        return
    import ctypes
    import _overlapped
    import _winapi
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    first = kernel.FindFirstChangeNotificationW
    first.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
    first.restype = wintypes.HANDLE
    again = kernel.FindNextChangeNotification
    close = kernel.FindCloseChangeNotification
    again.argtypes = close.argtypes = [wintypes.HANDLE]
    loop = asyncio.get_running_loop()
    try:
        tail = LobbyTail(path)
        stop = _overlapped.CreateEvent(None, False, False, None)
    except OSError:
        yield False
        return
    handle = first(str(path.parent), False, 1 | 8 | 16)
    if handle in (None, ctypes.c_void_p(-1).value):
        _winapi.CloseHandle(stop)
        yield False
        return

    def listen():
        while True:
            try:
                def emit(team):
                    loop.call_soon_threadsafe(on_lineup, team)
                match = tail.read(emit if on_lineup else None)
                if match:
                    loop.call_soon_threadsafe(on_match, match)
            except OSError:
                pass
            if _winapi.WaitForMultipleObjects([stop, handle], False, _winapi.INFINITE) == 0:
                return
            if not again(handle):
                return

    thread = Thread(target=listen, name="Deadlock lobby log", daemon=True)
    thread.start()
    try:
        yield True
    finally:
        _overlapped.SetEvent(stop)
        thread.join()
        close(handle)
        _winapi.CloseHandle(stop)
