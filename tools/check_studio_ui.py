"""Optional Chromium integration test. Requires Playwright and system chromium."""

import json, shutil, socket, tempfile, threading, time
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright
from quippy.server.app import create_app


def check(url):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
        errors = []
        host = browser.new_page()
        host.set_default_timeout(5000)
        host.on("pageerror", lambda error: errors.append(str(error)))
        room = host.request.post(
            url + "/api/rooms", data=dict(mode="doodle_duel", ruleset="7.0-preview", narrator="browser")
        ).json()
        code = room["room_code"]
        host.goto(url + "/host?room=" + code + "&token=" + room["host_token"])
        phones = []
        for i in range(3):
            data = host.request.post(
                url + f"/api/rooms/{code}/join", data={"name": "Player" + str(i)}
            ).json()
            page = browser.new_page(viewport=dict(width=360, height=740), reduced_motion="reduce")
            page.set_default_timeout(4500)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(
                "sessionStorage.setItem('quippy_session'," + json.dumps(json.dumps(data)) + ")"
            )
            page.goto(url + "/play?room=" + code)
            phones.append(page)
        host.select_option("#partyNight", label="Big Brain")
        assert host.locator("#playlistList select").count() == 3
        host.click("#startBtn")
        for step in range(2):
            for i, page in enumerate(phones):
                page.get_by_text("Pass drawing", exact=True).wait_for()
                canvas = page.locator("#actionContent canvas")
                loc = canvas.bounding_box()
                x, y = loc["x"] + 30, loc["y"] + 40
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x + 60, y + 30, steps=4)
                page.mouse.up()
                if i == 0:
                    page.reload()
                    page.locator(".studio-count").wait_for()
                    assert page.locator(".studio-count").inner_text().startswith("4" if step else "19")
                page.get_by_text("Pass drawing", exact=True).click()
                page.get_by_text("Pass drawing", exact=True).wait_for(state="hidden")
        for page in phones:
            page.locator(".studio-text").fill("duck ambulance")
            page.get_by_text("Lock guesses", exact=True).click()
        phones[0].get_by_text("Before & after", exact=True).wait_for()
        assert not errors, errors
        print("Three 360px phones, host presets, two drawing layers, reconnect and guesses passed.")
        browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(base_dir=Path(tmp), port=port, enable_storage=False), log_level="error"
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            check(f"http://127.0.0.1:{port}")
        finally:
            server.should_exit = True
            thread.join(timeout=4)
