"""Shark sign-in helper for Windows: get the sign-in address without the browser's developer tools.

Home Assistant's Shark IQ sign-in step asks for the address that Shark's login page
redirects to.  That address starts with com.sharkninja.shark:// and only the phone app
can open it, so a desktop browser shows nothing.  While this helper runs, Windows hands
that address to it instead, and the helper puts it on the clipboard.

How to use it:
    1. Run this file (double-click it, or:  python shark_signin_helper.py).
    2. In Home Assistant, click the sign-in link and sign in to Shark.
    3. When the browser asks whether to open Python, click Open.
    4. The helper shows the address and copies it.  Paste it into Home Assistant.

What it changes on this PC: one per-user registry entry,
HKEY_CURRENT_USER\\Software\\Classes\\com.sharkninja.shark, which is removed again when the
helper closes.  It needs no administrator rights and sends nothing anywhere.
"""

import os
import pathlib
import sys
import tempfile
import time

SCHEME = "com.sharkninja.shark"
KEY = rf"Software\Classes\{SCHEME}"
MARKER = "URL:Shark sign-in helper (temporary)"
CAPTURE_FILE = pathlib.Path(tempfile.gettempdir()) / "shark_signin_helper_address.txt"
WAIT_SECONDS = 15 * 60


def capture(address: str) -> None:
    """Called by Windows with the sign-in address: leave it for the waiting helper."""
    if address.startswith(SCHEME + "://"):
        temporary = CAPTURE_FILE.with_suffix(".tmp")
        temporary.write_text(address, encoding="utf-8")
        os.replace(temporary, CAPTURE_FILE)


def current_handler() -> str | None:
    """Return the description of whatever handles the address type now, or None."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return winreg.QueryValueEx(key, "")[0]
    except FileNotFoundError:
        return None


def register() -> None:
    """Make Windows hand com.sharkninja.shark:// addresses to this script."""
    import winreg

    executable = pathlib.Path(sys.executable)
    windowless = executable.with_name("pythonw.exe")
    command = f'"{windowless if windowless.exists() else executable}" "{pathlib.Path(__file__).resolve()}" --capture "%1"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, MARKER)
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command)


def unregister() -> None:
    """Remove the registry entry, if it is this helper's."""
    import winreg

    if current_handler() != MARKER:
        return
    for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY + sub)
        except FileNotFoundError:
            pass


def take_address() -> str | None:
    """Return the captured address once it has arrived, and forget it."""
    if not CAPTURE_FILE.exists():
        return None
    address = CAPTURE_FILE.read_text(encoding="utf-8").strip()
    CAPTURE_FILE.unlink(missing_ok=True)
    return address or None


def run_console() -> int:
    """Wait for the address in a console window."""
    print("Waiting for the Shark sign-in.")
    print("In Home Assistant, click the sign-in link and sign in.")
    print("When the browser asks whether to open Python, click Open.\n")
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        address = take_address()
        if address:
            print("Paste this address into Home Assistant:\n")
            print(address)
            return 0
        time.sleep(0.5)
    print("No sign-in arrived.  Run the helper again when you are ready.")
    return 1


def run_window(close_after_capture: bool = False) -> int:
    """Wait for the address in a small window, then copy it to the clipboard."""
    import tkinter as tk

    root = tk.Tk()
    root.title("Shark sign-in helper")
    root.geometry("560x250")
    root.attributes("-topmost", True)
    status = tk.Label(
        root,
        justify="left",
        wraplength=530,
        text=(
            "Waiting for the Shark sign-in.\n\n"
            "1. In Home Assistant, click the sign-in link and sign in to Shark.\n"
            "2. When the browser asks whether to open Python, click Open.\n\n"
            "Leave this window open until then."
        ),
    )
    status.pack(padx=14, pady=(14, 8), anchor="w")
    box = tk.Text(root, height=4, wrap="char")
    result = {"code": 1}
    started = time.monotonic()

    def copy(address: str) -> None:
        root.clipboard_clear()
        root.clipboard_append(address)
        root.update()  # keeps the clipboard filled after the window closes

    def check() -> None:
        address = take_address()
        if address:
            result["code"] = 0
            result["address"] = address
            copy(address)
            status.config(text="Copied.  Paste this address into Home Assistant (Ctrl+V), then close this window.")
            box.pack(padx=14, pady=(0, 8), fill="x")
            box.insert("1.0", address)
            box.config(state="disabled")
            tk.Button(root, text="Copy again", command=lambda: copy(address)).pack(pady=(0, 10))
            if close_after_capture:
                root.after(300, root.destroy)
            return
        if time.monotonic() - started > WAIT_SECONDS:
            status.config(text="No sign-in arrived.  Close this window and run the helper again when you are ready.")
            return
        root.after(500, check)

    root.after(500, check)
    root.mainloop()
    return result["code"]


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "--capture":
        capture(argv[1])
        return 0
    if sys.platform != "win32":
        print("This helper is for Windows.  On other systems, read the address from the browser's developer tools.")
        return 2

    existing = current_handler()
    if existing is not None and existing != MARKER:
        print(f"Another program already handles {SCHEME}:// addresses ({existing}).  Nothing was changed.")
        return 2

    CAPTURE_FILE.unlink(missing_ok=True)
    register()
    try:
        if "--console" in argv:
            return run_console()
        try:
            return run_window(close_after_capture="--close-after-capture" in argv)
        except ImportError:  # Python installed without tkinter
            return run_console()
    finally:
        unregister()
        CAPTURE_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
