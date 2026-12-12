"""Run Chromium with a fresh profile for browser acceptance checks."""

import base64
import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import websocket

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCAL = build_opener(ProxyHandler({}))


def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(8)


def chromium(executable=None):
    if executable:
        return Path(executable).resolve(strict=True)
    options = [shutil.which(name) for name in ("google-chrome", "chromium", "chrome", "msedge")]
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(variable):
            base = Path(os.environ[variable])
            options.extend(
                [
                    base / "Google/Chrome/Application/chrome.exe",
                    base / "Microsoft/Edge/Application/msedge.exe",
                ]
            )
    return next((Path(p) for p in options if p and Path(p).is_file()), None)


class Browser:
    def __init__(self, socket):
        self.socket = socket
        self.sequence = 0
        self.errors = []
        self.requests = []
        self.bad_responses = []

    def command(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps({"id": self.sequence, "method": method, "params": params}))
        while True:
            event = json.loads(self.socket.recv())
            if event.get("method") == "Runtime.exceptionThrown":
                self.errors.append(event["params"]["exceptionDetails"].get("text"))
            if event.get("method") == "Network.requestWillBeSent":
                self.requests.append(event["params"]["request"]["url"])
            if event.get("method") == "Network.responseReceived":
                response = event["params"]["response"]
                if response["status"] >= 400:
                    self.bad_responses.append((response["status"], response["url"]))
            if event.get("id") == self.sequence:
                if "error" in event:
                    raise RuntimeError(event["error"]["message"])
                return event.get("result", {})

    def js(self, expression):
        obj = self.command(
            "Runtime.evaluate",
            expression=expression,
            returnByValue=True,
            awaitPromise=True,
            userGesture=True,
        )
        if "exceptionDetails" in obj:
            raise RuntimeError(obj.get("result", {}).get("description", obj["exceptionDetails"]["text"]))
        return obj["result"].get("value")

    def wait(self, expression, seconds=12):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            result = self.js(expression)
            if result:
                return result
            time.sleep(0.08)
        message = self.js("document.getElementById('message')?.textContent")
        raise AssertionError(f"页面等候超时 {expression} ({message})")

    def go(self, url):
        self.command("Page.navigate", url=url)
        self.wait("document.readyState==='complete' && document.querySelector('#results [data-id]')!==null")

    def click(self, selector):
        self.wait(
            "(()=>{const e=document.querySelector("
            + json.dumps(selector)
            + ");return e && e.getClientRects().length && !e.disabled})()"
        )
        self.js("document.querySelector(" + json.dumps(selector) + ").click()")

    def value(self, selector, value, event="change"):
        target = "document.querySelector(" + json.dumps(selector) + ")"
        self.js(
            f"({target}.value={json.dumps(value)}, {target}.dispatchEvent(new Event({json.dumps(event)}, {{bubbles:true}})))"
        )

    def screenshot(self, path):
        path.write_bytes(base64.b64decode(self.command("Page.captureScreenshot", format="png")["data"]))

    def wait_tab(self, url):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if any(
                t["type"] == "page" and t["url"] == url
                for t in self.command("Target.getTargets")["targetInfos"]
            ):
                return
            time.sleep(0.1)
        raise AssertionError("浏览器没有打开预期的附件标签页")


def check_theme(tab, url, evidence=None):
    """Exercise both palettes in a new browser profile and leave dark mode active."""
    def emulate(scheme):
        tab.command("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
        tab.wait("getComputedStyle(document.documentElement).colorScheme === " + json.dumps(scheme))

    emulate("dark")
    assert tab.js("document.querySelector('.mast #theme-toggle').getAttribute('aria-pressed')") == "true"
    emulate("light")
    assert tab.js("""(() => {
        const button = document.querySelector('.mast #theme-toggle');
        const rect = button.getBoundingClientRect();
        return button.type === 'button' && button.getAttribute('aria-label') &&
            rect.width === rect.height && rect.width >= 36 && getComputedStyle(button).borderRadius === '50%';
    })()""")
    surface = "getComputedStyle(document.querySelector('.filter-box')).backgroundColor"
    light = tab.js(surface)
    tab.js("document.getElementById('theme-toggle').focus()")
    enter = dict(key="Enter", code="Enter", windowsVirtualKeyCode=13)
    tab.command("Input.dispatchKeyEvent", type="keyDown", text="\r", **enter)
    tab.command("Input.dispatchKeyEvent", type="keyUp", **enter)
    tab.wait("document.querySelector('#theme-toggle').getAttribute('aria-pressed') === 'true'")
    dark = tab.js(surface)
    assert light != dark
    tab.go(url)
    assert tab.js(surface) == dark
    assert tab.js("getComputedStyle(document.documentElement).colorScheme") == "dark"
    if evidence:
        tab.screenshot(evidence / "dark.png")
    tab.click("#theme-toggle")
    assert tab.js(surface) == light
    assert tab.js("document.querySelector('#theme-toggle').getAttribute('aria-pressed')") == "false"
    tab.click("#theme-toggle")


@contextmanager
def browser(profile, executable=None):
    exe = chromium(executable)
    if not exe:
        raise RuntimeError("请通过 --browser 指定 Chromium、Chrome 或 Edge 的可执行文件")
    profile.mkdir()
    proc = subprocess.Popen(
        [
            str(exe),
            "--headless=new",
            "--no-first-run",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-component-update",
            "--no-default-browser-check",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            "--window-size=1440,1080",
            "--user-data-dir=" + str(profile),
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
    )
    sock = None
    try:
        port_file = profile / "DevToolsActivePort"
        end = time.monotonic() + 20
        while not port_file.is_file():
            if proc.poll() is not None or time.monotonic() > end:
                raise RuntimeError("隔离浏览器未启动")
            time.sleep(0.1)
        prefix = "http://127.0.0.1:" + port_file.read_text().splitlines()[0]
        with LOCAL.open(prefix + "/json/list", timeout=8) as response:
            tab = next(x for x in json.load(response) if x["type"] == "page")
        sock = websocket.create_connection(
            tab["webSocketDebuggerUrl"],
            suppress_origin=True,
            timeout=16,
            http_no_proxy=["localhost", "127.0.0.1"],
        )
        tab = Browser(sock)
        tab.command("Page.enable")
        tab.command("Runtime.enable")
        yield tab
    finally:
        if sock:
            try:
                sock.send(json.dumps({"id": 999999, "method": "Browser.close"}))
                proc.wait(8)
            except (OSError, websocket.WebSocketException, subprocess.TimeoutExpired):
                pass
            sock.close()
        stop(proc)
