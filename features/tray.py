"""Windows system-tray icon and a global hotkey (Ctrl+Shift+Space), using pywin32 (no extra packages).

Runs on its own thread with a hidden window that receives tray clicks and the hotkey. The callbacks are
called on THAT thread, so the app passes functions that only post work to its UI queue.
"""
import ctypes
import logging
import threading

log = logging.getLogger("satvex.tray")

WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_HOTKEY = 0x0312
MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0002, 0x0004, 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 1
MENU_OPEN, MENU_QUICK, MENU_BRIEFING, MENU_QUIT = 1001, 1002, 1003, 1004


class TrayIcon:
    def __init__(self, icon_path, on_open, on_quick, on_briefing, on_quit, hotkey=True):
        self.icon_path = str(icon_path)
        self.on_open, self.on_quick, self.on_briefing, self.on_quit = on_open, on_quick, on_briefing, on_quit
        self.hotkey = hotkey
        self.hwnd = None
        self.hotkey_ok = False
        self._ready = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="satvex-tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3)
        return self.hwnd is not None

    def _run(self):
        try:
            import win32api
            import win32con
            import win32gui
        except ImportError:
            log.warning("pywin32 missing: no tray icon")
            self._ready.set()
            return
        try:
            hinst = win32api.GetModuleHandle(None)
            wc = win32gui.WNDCLASS()
            wc.hInstance = hinst
            wc.lpszClassName = "SATVEXTrayWindow"
            wc.lpfnWndProc = {WM_TRAY: self._on_tray, win32con.WM_COMMAND: self._on_command,
                              WM_HOTKEY: self._on_hotkey, win32con.WM_DESTROY: self._on_destroy}
            try:
                atom = win32gui.RegisterClass(wc)
            except win32gui.error:
                atom = wc.lpszClassName  # already registered (app restarted in the same process)
            self.hwnd = win32gui.CreateWindow(atom, "SATVEX tray", 0, 0, 0, 0, 0, 0, 0, hinst, None)
            try:
                icon = win32gui.LoadImage(hinst, self.icon_path, win32con.IMAGE_ICON, 0, 0,
                                          win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
            except Exception:
                icon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, (self.hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_MESSAGE |
                                                         win32gui.NIF_TIP, WM_TRAY, icon, "SATVEX"))
            if self.hotkey:
                self.hotkey_ok = bool(ctypes.windll.user32.RegisterHotKey(
                    self.hwnd, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_SPACE))
                if not self.hotkey_ok:
                    log.warning("Ctrl+Shift+Space is already used by another program")
        except Exception:
            log.exception("Tray icon failed")
            self.hwnd = None
            self._ready.set()
            return
        self._ready.set()
        win32gui.PumpMessages()  # runs until PostQuitMessage

    # ------------------------------------------------------------------ window messages (tray thread)
    def _on_tray(self, hwnd, msg, wparam, lparam):
        import win32con
        import win32gui
        if lparam == win32con.WM_LBUTTONUP:
            self.on_open()
        elif lparam == win32con.WM_RBUTTONUP:
            menu = win32gui.CreatePopupMenu()
            win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_OPEN, "Open SATVEX")
            win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_QUICK, "Quick Ask   (Ctrl+Shift+Space)")
            win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_BRIEFING, "Daily briefing")
            win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
            win32gui.AppendMenu(menu, win32con.MF_STRING, MENU_QUIT, "Quit SATVEX")
            x, y = win32gui.GetCursorPos()
            win32gui.SetForegroundWindow(hwnd)  # so the menu closes when you click elsewhere
            win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, x, y, 0, hwnd, None)
            win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        return True

    def _on_command(self, hwnd, msg, wparam, lparam):
        action = {MENU_OPEN: self.on_open, MENU_QUICK: self.on_quick, MENU_BRIEFING: self.on_briefing,
                  MENU_QUIT: self.on_quit}.get(wparam & 0xFFFF)
        if action:
            action()
        return True

    def _on_hotkey(self, hwnd, msg, wparam, lparam):
        if wparam == HOTKEY_ID:
            self.on_quick()
        return True

    def _on_destroy(self, hwnd, msg, wparam, lparam):
        import win32gui
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, 0))
        except Exception:
            pass
        if self.hotkey_ok:
            ctypes.windll.user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        win32gui.PostQuitMessage(0)
        return True

    # ------------------------------------------------------------------ any thread
    def notify(self, title, message):
        """Small balloon notification from the tray icon."""
        if not self.hwnd:
            return
        try:
            import win32gui
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, (self.hwnd, 0, win32gui.NIF_INFO, WM_TRAY, 0, "SATVEX",
                                                            message[:250], 10, title[:60]))
        except Exception as exc:
            log.info("Balloon failed: %s", exc)

    def stop(self):
        if self.hwnd:
            try:
                import win32con
                import win32gui
                win32gui.PostMessage(self.hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
