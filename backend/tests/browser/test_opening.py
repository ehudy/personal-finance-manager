"""Opening the finished interface in a real browser, and what it protects against."""

import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import Browser, Page, expect

READY = "Dashboard"


def heading(page: Page, text: str) -> None:
    expect(page.get_by_role("heading", name=text, exact=True)).to_be_visible(timeout=10_000)


def test_opening_the_application(page: Page, launcher) -> None:
    problems: list[str] = []
    addresses: list[str] = []
    page.on("console", lambda message: problems.append(message.text) if message.type in {"error", "warning"} else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: addresses.append(request.url))

    address = launcher.start()
    base = address.partition("/#")[0]
    page.goto(address)
    heading(page, READY)
    assert page.url == f"{base}/dashboard"
    assert page.evaluate("history.length") <= 2
    page.reload()
    heading(page, READY)
    expect(page.get_by_text("This is the test version.")).to_be_visible()
    page.get_by_role("link", name="Settings").click()
    expect(page.get_by_text(str(launcher.settings.data))).to_be_visible()
    assert problems == []

    assert addresses
    assert all(address.startswith(base) for address in addresses)


def test_without_a_key_nothing_is_shown(page: Page, browser: Browser, launcher) -> None:
    address = launcher.start()
    page.goto(address.partition("#")[0])
    heading(page, "This page is not connected.")
    expect(page.get_by_text("Open the application with its shortcut.")).to_be_visible()
    assert str(launcher.settings.data) not in page.content()

    page.goto("about:blank")
    page.goto(address)
    heading(page, READY)
    with browser.new_context() as second:
        other = second.new_page()
        other.goto(address)
        heading(other, "This link was already used or is too old.")


def test_a_link_in_another_tab_is_explained(page: Page, launcher) -> None:
    """The key belongs to one tab only. The other one must say what to do."""
    page.goto(launcher.start())
    heading(page, READY)
    with page.context.expect_page() as opened:
        page.get_by_role("link", name="Payees").click(modifiers=["ControlOrMeta"])
    heading(opened.value, "This page is not connected.")
    expect(opened.value.get_by_text("a copied address or another tab does not work")).to_be_visible()


def test_a_page_from_before_a_restart_is_explained(page: Page, launcher) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    launcher.settings.config_file.write_text(f"port = {port}\n", encoding="utf-8")
    page.goto(launcher.start())
    heading(page, READY)
    page.get_by_role("button", name="New account").click()
    page.get_by_label("Name", exact=True).fill("Bank A")
    launcher.ok("stop")
    address = launcher.start()
    page.get_by_role("button", name="Create").click()
    expect(page.get_by_role("alert")).to_contain_text("The application was started again, or a backup was restored.")
    expect(page.get_by_text("What you see may be out of date.")).to_be_visible()
    expect(page.get_by_label("Name", exact=True)).to_have_value("Bank A")
    page.reload()
    heading(page, "This page is no longer connected.")
    page.goto("about:blank")
    page.goto(address)
    heading(page, READY)


def test_a_stopped_application_is_noticed(page: Page, launcher) -> None:
    page.goto(launcher.start())
    heading(page, READY)
    launcher.ok("stop")
    page.wait_for_timeout(1100)  # what is younger than a second is not loaded again
    page.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
    expect(page.get_by_text("The application is not running.")).to_be_visible()


def test_the_page_cannot_run_or_load_anything_foreign(page: Page, launcher) -> None:
    page.goto(launcher.start())
    heading(page, READY)
    result = page.evaluate("""async () => {
        const script = document.createElement("script");
        script.textContent = "window.smuggled = true";
        document.body.append(script);
        const image = new Image();
        const picture = new Promise((done) => {
          image.onload = () => done("loaded");
          image.onerror = () => done("blocked");
        });
        image.src = "https://example.com/picture.png";
        const sending = await fetch("https://example.com/").then(() => "sent", () => "blocked");
        return { smuggled: window.smuggled === true, picture: await picture, sending };
    }""")
    assert result == {"smuggled": False, "picture": "blocked", "sending": "blocked"}


@pytest.fixture
def malicious_website() -> Iterator[str]:
    """Another website that is open in the same browser."""

    class Site(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>Other website</title>")

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield f"http://localhost:{server.server_port}/"
    server.shutdown()
    thread.join()
    server.server_close()


def test_a_malicious_website_gets_nothing(page: Page, launcher, malicious_website: str) -> None:
    address = launcher.start()
    base = address.partition("/#")[0]
    page.goto(address)
    heading(page, READY)
    key = page.evaluate("sessionStorage.getItem('pfm-session')")
    other = page.context.new_page()
    other.goto(malicious_website)
    # Even if it knew the session key, it could not use it.
    result = other.evaluate(
        """async ([base, key]) => {
        const attempt = (path, options) => fetch(base + path, options).then((r) => r.text(), () => "blocked");
        const element = (name, address) => new Promise((done) => {
          const item = document.createElement(name);
          item.onload = () => done("loaded");
          item.onerror = () => done("blocked");
          item.src = address;
          document.body.append(item);
        });
        return {
          page: await attempt("/"),
          status: await attempt("/api/status"),
          withKey: await attempt("/api/status", { headers: { "X-PFM-Session": key } }),
          change: await attempt("/api/session", { method: "POST", body: '{"key":"x"}' }),
          stop: await attempt("/api/launcher/stop", { method: "POST", mode: "no-cors" }),
          script: await element("script", base + "/api/status"),
          picture: await element("img", base + "/icon.svg"),
        };
      }""",
        [base, key],
    )
    assert set(result.values()) == {"blocked"}, result
    other.evaluate(
        "(address) => { const f = document.createElement('iframe'); f.src = address; document.body.append(f); }", base
    )
    other.wait_for_timeout(500)
    frame = other.frames[1]
    # In Firefox, a refused page becomes an error page without an address, which cannot be read.
    assert frame.url == "" or "Personal Finance Manager" not in frame.content()

    log = (launcher.settings.logs / "pfm.log").read_text(encoding="utf-8")
    assert log.count("refused foreign_origin") >= 3
    assert "refused launcher_only" in log
    assert launcher.run("status").returncode == 0
