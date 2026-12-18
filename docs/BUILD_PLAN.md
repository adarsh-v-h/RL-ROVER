# Build Plan

How the design in [PIPELINE_DESIGN.md](PIPELINE_DESIGN.md) is built: ten steps, one pull request each, every one stacked on the one before. Tests come first. They use only the boundaries listed here, never the inside of a part.

## Steps

| # | Branch | What |
|---|---|---|
| 1 | `rover/01-setup` | Python project, shared types, settings, model files |
| 2 | `rover/02-test-rover` | Fake camera and fake rover |
| 3 | `rover/03-video-and-link` | Video receiver and rover link |
| 4 | `rover/04-controller` | Modes and stop rules |
| 5 | `rover/05-web-page` | Video, keyboard driving, STOP |
| 6 | `rover/06-recorder` | Saving and compressing |
| 7 | `rover/07-model` | Depth model, metres, steering |
| 8 | `rover/08-firmware` | Camera and main board code |
| 9 | `rover/09-whole-system` | `main.py` and tests of everything together |
| 10 | `rover/10-comparison` | Report that compares both models |

## Shared types, `app/types.py`

Frozen dataclasses. Times are seconds since 1970. Every part that needs the time takes a `now` function, so tests control the clock. The types only hold values and check nothing. Fields that may be `None` have `None` as their default and come last; all others are required, in the order shown.

| Type | Fields |
|---|---|
| `Image` | `number`, `received_at`, `jpeg`, `camera_number`, `captured_ms` (the last two may be `None`) |
| `Command` | `speed` (-100 to 100), `angle` (-90 to 90), `stop` |
| `Decision` | `command`, `mode`, `decided_by`, `reason`, `image_number` (may be `None`) |
| `Sent` | `decision`, `sent_at`, `left_power`, `right_power`, `result`, `replied_at`, `reply_left`, `reply_right` (the last three may be `None`) |
| `ModelAnswer` | `image_number`, `image_received_at`, `answered_at`, `took_ms`, `speed`, `angle`, `blocked` |
| `ShadowAnswer` | `received_at`, `decision`, `score_left`, `score_centre`, `score_right`, `confidence`, `camera_number` (the last may be `None`) |
| `Drop` | `started_at`, `lost`, `action`, `ended_at` (the last may be `None`) |

The allowed words for `mode`, `decided_by`, `result`, `decision`, `lost` and `action` are the ones in [DB_DESIGN.md](DB_DESIGN.md).

## Boundaries under test

| Part | Boundary | Catches | Misses |
|---|---|---|---|
| Fake camera, fake rover | Their HTTP and WebSocket addresses | A fake that does not follow the real protocol | Real Wi-Fi and real timing |
| Video receiver | Images handed out while a fake camera serves | Broken images, wrong numbers, no reconnect | The real camera's speed |
| Rover link | What the fake rover receives, and the `Sent` results | Wrong power, late stop, queued commands | Real motors |
| Controller | Inputs with a set clock, then the next `Decision` | Every stop rule and mode change | Thread timing |
| Web page | HTTP and WebSocket of the server, and a real browser with key presses | Keys, arrows, STOP, lost focus | How driving feels |
| Recorder | The folder and the database it leaves | Lost rows, images that do not come back exactly | A power cut |
| Metres and steering | Distances in, speed and angle out | Wrong direction, jumps, no stop when blocked | The real floor |
| Firmware | It compiles; the protocol below | Build errors | Everything on the real boards |
| Whole system | The running program with both fakes | Parts that do not fit together | The real rover |

## Messages between laptop and rover

WebSocket on `ws://192.168.4.1:81/`, JSON text, one message each. The rover is the server. Positive motor values mean forward.

| From | Message | When |
|---|---|---|
| Rover | `{"type":"hello","timeout_ms":300}` | Right after connecting |
| Laptop | `{"seq":880,"stop":false,"left":102,"right":78}` | Every 50 ms, and at once for a stop |
| Rover | `{"type":"motors","seq":880,"left":102,"right":78,"by":"laptop"}` | Reply to each command |
| Rover | `{"type":"motors","seq":null,"left":0,"right":0,"by":"timeout"}` | It changed the motors by itself; `by` is `timeout` or `dashboard` |
| Rover | `{"type":"shadow","image":1842,"decision":"left","scores":[0.6,0.4,0.3],"confidence":0.3}` | After each decision of the math model; scores are left, centre, right |

The camera serves `GET :80/stream` (MJPEG with `Content-Length`, `X-Image-Number` and `X-Captured-Ms` before each image) and `GET :81/latest` (one JPEG with the same two headers, only an image already sent on the stream, or status 503 when there is none). When nobody has read the stream for 2 seconds, `/latest` gives the newest image, so the rover's own dashboard still has a picture without the laptop.

A stop on the rover's dashboard holds for 500 ms: the rover ignores driving commands from the laptop in that time, and the laptop goes to Stopped when the message arrives.

## Settings, `app/settings.py`

`load_settings(path=None)` returns a frozen dataclass `Settings`. Without a path, or for a name missing in the file, the default is used. The file is TOML. A path that does not exist raises `FileNotFoundError`. An unknown name, a value of the wrong type or a value outside its limits raises `ValueError` with the name in the message.

The powers, `forward_sign`, `auto_max_speed` and `max_rover_timeout_ms` are whole numbers. The `_s` and `_gb` values may be whole or decimal. `swap_sides` is true or false, and true or false is never accepted as a number. The folders are text, relative to the repo root.

| Name | Default | Limits |
|---|---|---|
| `camera_stream_url` | `http://192.168.4.50/stream` | |
| `rover_http_url` | `http://192.168.4.1` | |
| `rover_ws_url` | `ws://192.168.4.1:81/` | |
| `min_power`, `max_power` | 65, 190 | 0 to 255, and min below max (the message names both) |
| `forward_sign` | 1 | 1 or -1 |
| `swap_sides` | false | |
| `auto_max_speed` | 40 | 0 to 100 |
| `max_image_age_s` | 0.5 | above 0 |
| `page_silence_s` | 0.3 | above 0 |
| `restart_limit_s` | 1.0 | above 0 |
| `drop_window_s` | 5.0 | above 0 |
| `max_rover_timeout_ms` | 300 | above 0 |
| `recordings_dir` | `recordings` | |
| `min_free_gb` | 2.0 | 0 or more |
| `model_dir` | `models/depth-anything-v2-small` | |

## Project and model files

- `pyproject.toml` at the repo root, Python 3.13, managed with `uv` and a committed `uv.lock`. Tests run with `uv run pytest` from the repo root. The marker `model` is for tests that need the model files.
- `uv run python -m app.model_files` downloads Depth Anything V2 Small into `model_dir`: the weights, the model settings and the image processor settings, at one fixed revision. A second run changes nothing. A file that does not match its known SHA-256 is an error. `models/` is not in git.
