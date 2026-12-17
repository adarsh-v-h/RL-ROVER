import io
import re
import threading
import time

import pytest
from PIL import Image as Picture
from playwright.sync_api import sync_playwright

from app.controller import State
from app.types import Image
from tests.test_web import Site, wait_for

GOOD = State("manual", "normal", True, True)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome")
        yield chrome
        chrome.close()


class Driver:
    def __init__(self, site, page):
        self.site, self.page = site, page
        self.errors = []
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.goto(f"http://{site.host}/")
        assert wait_for(lambda: site.controller.persons), "the page sends nothing"

    def down(self, *keys):
        for key in keys:
            self.page.keyboard.down(key)

    def up(self, *keys):
        for key in keys:
            self.page.keyboard.up(key)

    def after(self, seconds):
        """What the page sent in the next `seconds`."""
        start = len(self.site.controller.persons)
        self.page.wait_for_timeout(seconds * 1000)
        return self.site.controller.persons[start:]

    def newest(self):
        return self.site.controller.persons[-1]

    def visible(self, name):
        return self.page.locator(f"#{name}").is_visible()

    def arrows(self):
        return [side for side in ("up", "down", "left", "right") if self.visible(f"arrow-{side}")]

    def text(self, name, expected):
        self.page.wait_for_function(
            "([id, text]) => document.getElementById(id).innerText.trim() === text",
            arg=[name, expected],
            timeout=3000,
        )


@pytest.fixture
def drive(browser):
    with Site() as site:
        site.controller.now = GOOD
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        driver = Driver(site, page)
        yield driver
        page.close()
        assert driver.errors == []


def test_sends_every_50_ms_also_without_a_key(drive):
    sent = drive.after(2)
    assert 28 <= len(sent) <= 46
    assert set(sent) == {(0, 0, 0)}


@pytest.mark.parametrize("key", ["KeyW", "ArrowUp"])
def test_forward_builds_up_and_falls_back(drive, key):
    drive.down(key)
    speeds = [speed for speed, _, _ in drive.after(2.2)]
    assert speeds == sorted(speeds)
    assert speeds[-1] == 100
    assert 18 <= sum(0 < speed < 100 for speed in speeds) <= 36, "0 to 100 must take about 1.5 s"
    assert drive.newest() == (100, 0, 1)
    drive.up(key)
    falling = [speed for speed, _, _ in drive.after(1)]
    assert falling[-1] == 0
    assert 2 <= sum(0 < speed < 100 for speed in falling) <= 9


def test_back_brakes_first_and_then_reverses(drive):
    drive.down("KeyW")
    drive.after(2.2)
    drive.up("KeyW")
    drive.down("KeyS")
    speeds = [speed for speed, _, _ in drive.after(2.6)]
    assert speeds == sorted(speeds, reverse=True)
    assert speeds[-1] == -100
    assert 2 <= sum(0 < speed < 100 for speed in speeds) <= 9, "braking is quick"
    assert 18 <= sum(-100 < speed < 0 for speed in speeds) <= 36, "reversing is slow"


@pytest.mark.parametrize(("key", "sign"), [("KeyD", 1), ("ArrowRight", 1), ("KeyA", -1), ("ArrowLeft", -1)])
def test_steering_while_driving(drive, key, sign):
    drive.down("KeyW")
    drive.after(1)
    drive.down(key)
    angles = [angle * sign for _, angle, _ in drive.after(1.2)]
    assert angles == sorted(angles)
    assert angles[-1] == pytest.approx(40, abs=0.5)
    assert sum(0 < angle < 39 for angle in angles) >= 4, "it must turn in gradually"
    drive.up(key)
    back = [angle * sign for _, angle, _ in drive.after(1.2)]
    assert back[-1] == 0
    assert drive.newest()[0] == 100


@pytest.mark.parametrize(("key", "sign"), [("KeyD", 1), ("ArrowLeft", -1)])
def test_turning_alone_is_slow_and_on_the_spot(drive, key, sign):
    drive.down(key)
    sent = drive.after(1.2)
    assert sent[-1] == (pytest.approx(30, abs=0.5), 90 * sign, 1)
    assert all(0 <= speed <= 30 for speed, _, _ in sent)
    drive.up(key)
    assert drive.after(1.2)[-1] == (0, 0, 1)


def test_letting_go_of_forward_in_a_turn_never_spins_fast(drive):
    drive.down("KeyW", "KeyD")
    drive.after(2.2)
    drive.up("KeyW")
    sent = drive.after(1.2)
    assert all(abs(angle) <= 40 or speed <= 30 for speed, angle, _ in sent)
    assert sent[-1][:2] == (pytest.approx(30, abs=0.5), 90)


def test_opposite_keys_cancel(drive):
    drive.down("KeyW", "KeyS")
    assert drive.after(0.6)[-1][0] == 0
    drive.up("KeyW", "KeyS")
    drive.down("KeyA", "KeyD")
    assert drive.after(0.8)[-1][1] == 0


def test_presses_count_new_keys_only(drive):
    drive.down("KeyW", "KeyW", "KeyW", "ArrowUp", "KeyD")
    assert drive.after(0.3)[-1][2] == 3
    drive.up("KeyW", "ArrowUp", "KeyD")
    drive.down("KeyX", "Space")
    drive.up("KeyX", "Space")
    drive.down("KeyW")
    assert drive.after(0.3)[-1][2] == 4
    drive.page.reload()
    assert wait_for(lambda: drive.newest()[2] == 0, 5)


def test_arrows_show_only_the_keys_that_are_held(drive):
    assert drive.arrows() == []
    drive.down("KeyW", "KeyA")
    drive.after(0.15)
    assert drive.arrows() == ["up", "left"]
    drive.up("KeyW", "KeyA")
    drive.down("ArrowDown", "ArrowRight")
    drive.after(0.15)
    assert drive.arrows() == ["down", "right"]
    drive.up("ArrowDown")
    drive.after(0.15)
    assert drive.arrows() == ["right"]


def test_one_direction_with_two_keys_stays_until_both_are_up(drive):
    drive.down("KeyW", "ArrowUp")
    drive.up("KeyW")
    speeds = [speed for speed, _, _ in drive.after(1)]
    assert speeds[-1] > speeds[0] and drive.arrows() == ["up"]


HIDE = """hidden => {
    Object.defineProperty(document, 'hidden', {value: hidden, configurable: true});
    Object.defineProperty(document, 'visibilityState',
        {value: hidden ? 'hidden' : 'visible', configurable: true});
    document.dispatchEvent(new Event('visibilitychange'))
}"""


@pytest.mark.parametrize(
    "how", ["blur", "hidden", "Meta", "Control", "Alt", "Space", "stop", "manual", "right click"]
)
def test_everything_is_let_go_at_once(drive, how):
    drive.down("KeyW", "KeyD")
    drive.after(1)
    start = len(drive.site.controller.persons)
    if how == "blur":
        drive.page.evaluate("window.dispatchEvent(new Event('blur'))")
    elif how == "hidden":
        drive.page.evaluate(HIDE, True)
    elif how == "right click":
        drive.page.mouse.click(640, 300, button="right")
    elif how in ("stop", "manual"):
        drive.page.locator(f"#{how}").click()
    else:
        drive.down(how)
    drive.after(0.12)
    drive.down("KeyW")  # the key is still held, so the browser only repeats it
    sent = drive.after(0.5)
    assert {(speed, angle) for speed, angle, _ in sent} == {(0, 0)}
    changed = [(speed, angle) for speed, angle, _ in drive.site.controller.persons[start:]]
    first = changed.index((0, 0))
    assert set(changed[first:]) == {(0, 0)} and len(set(changed[:first])) <= 8, "not slowly"
    assert min(speed for speed, _ in changed[:first] or [(100, 0)]) > 50, "not slowly"
    assert drive.arrows() == []
    if how == "hidden":
        drive.page.evaluate(HIDE, False)
    if how in ("Meta", "Control", "Alt", "Space"):
        drive.up(how)
    drive.up("KeyW", "KeyD")
    drive.down("KeyW")
    assert drive.after(0.5)[-1][0] > 5, "a new press must drive again"


def test_space_is_stop_and_never_clicks_a_button(drive):
    drive.page.locator("#manual").click()
    drive.page.locator("#manual").focus()
    drive.page.keyboard.press("Space")
    drive.after(0.3)
    assert drive.site.controller.modes == ["manual"]
    assert drive.site.controller.stops == 1


def test_the_buttons(drive):
    assert drive.page.locator("button, a, input, select").count() == 3
    drive.page.locator("#auto").click()
    drive.page.locator("#stop").click()
    drive.page.locator("#manual").click()
    drive.after(0.2)
    assert drive.site.controller.modes == ["auto", "manual"]
    assert drive.site.controller.stops == 1
    assert drive.page.locator("#manual").get_attribute("aria-pressed") == "true"
    assert drive.page.locator("#auto").get_attribute("aria-pressed") == "false"


def test_the_speed_bar(drive):
    bar = drive.page.locator("#speed")
    assert bar.get_attribute("role") == "meter"
    assert bar.get_attribute("aria-valuenow") == "0"
    drive.down("KeyW")
    drive.after(2)
    assert bar.get_attribute("aria-valuenow") == "100"


@pytest.mark.parametrize(
    ("state", "text"),
    [
        (("manual", "normal"), "Manual: you drive."),
        (("auto", "normal"), "Auto: the model drives."),
        (("manual", "waiting_for_key"), "Manual: press a drive key."),
        (("auto", "waiting_for_model"), "Auto: waiting for the model."),
        (("stopped", "program_start"), "Stopped. Choose a mode."),
        (("stopped", "stop_pressed"), "Stopped by you."),
        (("stopped", "rover_silent"), "Stopped: the rover does not answer."),
        (("manual", "rover_silent"), "Waiting: the rover does not answer."),
        (("auto", "image_too_old"), "Waiting: the video or the model is too slow."),
        (("stopped", "page_silent"), "Stopped: this page was silent."),
        (("stopped", "repeated_drops"), "Stopped: the connection dropped too often."),
        (("stopped", "rover_refused"), "Stopped: the rover refused a command."),
        (("stopped", "dashboard_stop"), "Stopped: somebody pressed stop on the rover's page."),
        (("stopped", "rover_timeout_long"), "Stopped: the rover's own stop time is too long."),
        (("stopped", "blocked"), "Stopped: no free way was found."),
        (("stopped", "program_silent"), "Stopped: the program was too slow."),
    ],
)
def test_the_status_line(drive, state, text):
    drive.site.controller.now = State(*state, True, True)
    drive.text("status", text)


def test_lamps_warnings_and_refusals(drive):
    assert not drive.visible("no-video") and not drive.visible("warning") and not drive.visible("offline")
    drive.site.controller.now = State("manual", "normal", False, False)
    drive.page.locator("#no-video").wait_for(state="visible", timeout=2000)
    assert drive.page.locator("#camera").get_attribute("data-ok") == "false"
    assert drive.page.locator("#rover").get_attribute("data-ok") == "false"
    drive.site.warning = "disk_full"
    drive.text("warning", "The disk is nearly full. Images are not saved.")
    drive.site.warning = None
    drive.page.locator("#warning").wait_for(state="hidden", timeout=2000)
    drive.site.controller.refuse = "no_video"
    drive.page.locator("#auto").click()
    drive.text("message", "Auto is not possible: there is no video.")
    drive.site.controller.refuse = None
    drive.page.locator("#manual").click()
    drive.text("message", "")


def picture(color):
    out = io.BytesIO()
    Picture.new("RGB", (320, 240), color).save(out, "JPEG")
    return out.getvalue()


def red():
    return picture((250, 0, 0))


LOOK = """() => { const c = document.getElementById('video');
    const p = c.getContext('2d').getImageData(c.width >> 1, c.height >> 1, 1, 1).data;
    return [p[0], p[2]] }"""


def test_the_video_is_drawn(drive):
    for number, (color, is_red) in enumerate([((250, 0, 0), True), ((0, 0, 250), False)], 1):
        drive.site.image = Image(number, 0.0, picture(color))
        drive.page.wait_for_timeout(400)
        r, b = drive.page.evaluate(LOOK)
        assert (r > 200 and b < 50) if is_red else (b > 200 and r < 50)
    drive.site.image = Image(3, 0.0, b"\xff\xd8 broken")
    drive.page.wait_for_timeout(200)
    drive.site.image = Image(4, 0.0, picture((250, 0, 0)))
    drive.page.wait_for_timeout(400)
    assert drive.page.evaluate(LOOK)[0] > 200, "a broken image must not end the video"


def test_the_page_fits_the_window(drive):
    for width, height in ((1280, 720), (1440, 900), (1024, 640)):
        drive.page.set_viewport_size({"width": width, "height": height})
        tall, wide = drive.page.evaluate(
            "() => [document.documentElement.scrollHeight, document.documentElement.scrollWidth]"
        )
        assert tall <= height and wide <= width
        box = drive.page.locator("#stop").bounding_box()
        assert box["y"] + box["height"] <= height and box["x"] + box["width"] <= width
    small = drive.page.evaluate(
        """() => [...document.querySelectorAll('body *')].filter(e => e.innerText && e.children.length === 0
        && parseFloat(getComputedStyle(e).fontSize) < 14).map(e => e.id || e.innerText)"""
    )
    assert small == []


def test_a_second_window_takes_over(drive, browser):
    second = browser.new_page()
    second.goto(f"http://{drive.site.host}/")
    drive.text("offline", "This page was opened somewhere else. Reload to drive here.")
    second.bring_to_front()
    second.wait_for_timeout(1500)
    assert second.locator("#offline").is_hidden()
    drive.text("offline", "This page was opened somewhere else. Reload to drive here.")
    drive.down("KeyW")
    assert {speed for speed, _, _ in drive.after(0.5)} == {0}
    drive.up("KeyW")
    drive.page.keyboard.press("Space")
    assert wait_for(lambda: drive.site.controller.stops == 1), "STOP must also work from the old window"
    second.close()


def test_a_lost_program_is_shown(browser):
    with Site() as site:
        site.controller.now = GOOD
        page = browser.new_page()
        driver = Driver(site, page)
        driver.down("KeyW")
        driver.after(0.5)
    driver.text("offline", "No connection to the program.")
    page.close()


def cut(site):
    for connection in list(site.server.server_state.connections):
        connection.loop.call_soon_threadsafe(connection.transport.abort)


def test_connects_again_by_itself(drive):
    drive.down("KeyW")
    drive.after(0.5)
    cut(drive.site)
    drive.page.locator("#offline").wait_for(state="visible", timeout=2000)
    drive.page.locator("#offline").wait_for(state="hidden", timeout=3000)
    sent = drive.after(0.6)
    assert len(sent) > 5
    assert {speed for speed, _, _ in sent} == {0}, "a key from before must be pressed again"
    drive.site.image = Image(1, 0.0, red())
    drive.page.wait_for_timeout(400)
    assert drive.page.evaluate(LOOK)[0] > 200, "the video comes back too"


def test_stop_without_a_connection_is_sent_later(drive):
    cut(drive.site)
    drive.page.locator("#offline").wait_for(state="visible", timeout=2000)
    drive.page.keyboard.press("Space")
    assert drive.site.controller.stops == 0
    drive.page.locator("#offline").wait_for(state="hidden", timeout=3000)
    drive.after(0.6)
    assert drive.site.controller.stops == 1


@pytest.mark.parametrize("mode", ["auto", "manual"])
@pytest.mark.parametrize("how", ["blur", "hidden"])
def test_auto_stops_when_the_keyboard_is_lost(drive, how, mode):
    drive.site.controller.now = State(mode, "normal", True, True)
    drive.after(0.3)
    drive.page.evaluate(*(("window.dispatchEvent(new Event('blur'))",) if how == "blur" else (HIDE, True)))
    drive.after(0.2)
    assert drive.site.controller.stops == (1 if mode == "auto" else 0)


def test_auto_counts_from_the_click(drive):
    drive.page.evaluate("document.getElementById('auto').click(); window.dispatchEvent(new Event('blur'))")
    drive.after(0.2)
    assert (drive.site.controller.modes, drive.site.controller.stops) == (["auto"], 1)


@pytest.mark.parametrize("held", ["Alt", "Meta", "Control", "KeyW", "Shift"])
def test_space_stops_with_any_other_key(drive, held):
    drive.down(held)
    drive.page.keyboard.press("Space")
    drive.after(0.2)
    assert drive.site.controller.stops == 1


def test_a_turn_on_the_spot_ends_with_its_key(drive):
    drive.down("KeyD")
    drive.after(1)
    drive.up("KeyD")
    drive.after(0.12)
    assert {(speed, angle) for speed, angle, _ in drive.after(0.5)} == {(0, 0)}


def test_buttons_and_lamps_follow_the_state(drive):
    def pressed():
        return [drive.page.locator(f"#{name}").get_attribute("aria-pressed") for name in ("manual", "auto")]

    assert wait_for(lambda: pressed() == ["true", "false"])
    assert drive.page.locator("#camera").get_attribute("data-ok") == "true"
    assert drive.page.locator("#rover").get_attribute("data-ok") == "true"
    drive.site.controller.now = State("auto", "normal", True, True)
    assert wait_for(lambda: pressed() == ["false", "true"])
    drive.site.controller.now = State("stopped", "stop_pressed", True, True)
    assert wait_for(lambda: pressed() == ["false", "false"])


@pytest.mark.parametrize(
    ("reason", "text"),
    [
        ("rover_timeout_unknown", "Auto is not possible: the rover did not say its stop time."),
        ("rover_timeout_long", "Auto is not possible: the rover's own stop time is too long."),
    ],
)
def test_a_refusal_goes_away_after_five_seconds(drive, reason, text):
    drive.site.controller.refuse = reason
    drive.page.locator("#auto").click()
    drive.text("message", text)
    drive.page.wait_for_timeout(3500)
    drive.text("message", text)
    drive.page.wait_for_timeout(2000)
    drive.text("message", "")


def test_a_failed_recording_is_told(drive):
    drive.site.warning = "write_failed"
    drive.text("warning", "Recording failed. Some data is not saved.")


def test_stop_is_the_largest_button_and_red(drive):
    areas = {}
    for name in ("stop", "manual", "auto"):
        box = drive.page.locator(f"#{name}").bounding_box()
        areas[name] = box["width"] * box["height"]
    assert areas["stop"] > max(areas["manual"], areas["auto"])
    color = drive.page.evaluate("() => getComputedStyle(document.getElementById('stop')).backgroundColor")
    r, g, b = (float(v) for v in re.findall(r"[\d.]+", color)[:3])
    assert r > 2 * g and r > 2 * b


def test_everything_comes_from_this_laptop(browser):
    with Site() as site:
        site.controller.now = GOOD
        page = browser.new_page()
        asked = []
        page.on("request", lambda request: asked.append(request.url))
        Driver(site, page)
        page.close()
        assert asked and all(url.startswith((f"http://{site.host}/", "data:", "blob:")) for url in asked)


def test_the_bar_shows_the_speed_of_the_model_in_auto(drive):
    bar = drive.page.locator("#speed")
    drive.site.controller.now = State("auto", "normal", True, True, 37.6)
    assert wait_for(lambda: bar.get_attribute("aria-valuenow") == "38")
    drive.site.controller.now = State("stopped", "stop_pressed", True, True)
    assert wait_for(lambda: bar.get_attribute("aria-valuenow") == "0")


def test_a_program_that_hangs_is_shown(drive):
    real = drive.site.controller.state
    hang = threading.Event()

    def slow():
        if hang.is_set():
            hang.clear()
            time.sleep(2.5)
        return real()

    drive.site.controller.state = slow
    hang.set()
    drive.page.locator("#offline").wait_for(state="visible", timeout=2000)
    drive.page.locator("#offline").wait_for(state="hidden", timeout=5000)
