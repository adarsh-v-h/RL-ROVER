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

The camera serves `GET :80/stream` (MJPEG with `Content-Length`, `X-Image-Number` and `X-Captured-Ms` before each image), as HTTP/1.1 with `Transfer-Encoding: chunked`: one chunk for the part's headers, one for the JPEG and one for the line end after it, and `GET :81/latest` (one JPEG with the same two headers, only an image already sent on the stream, or status 503 when there is none). When nobody has read the stream for 2 seconds, `/latest` gives the newest image, so the rover's own dashboard still has a picture without the laptop.

A stop on the rover's dashboard holds for 500 ms: the rover ignores driving commands from the laptop in that time, and the laptop goes to Stopped when the message arrives. In that time it answers a driving command with its real motor values and `by` `dashboard`.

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
| `blocked_limit_s` | 5.0 | above 0 |
| `max_rover_timeout_ms` | 300 | above 0 |
| `recordings_dir` | `recordings` | |
| `min_free_gb` | 2.0 | 0 or more |
| `model_dir` | `models/depth-anything-v2-small` | |
| `floor_bottom_m` | 0.25 | above 0 and below `floor_line_m`; metres on the floor from below the lens to the bottom edge of the picture |
| `floor_line_m` | 0.50 | above 0; the same to the line at three quarters of the picture's height |
| `camera_view_deg` | 54 | above 0, below 180; the width of the view |
| `camera_ahead_m` | 0.10 | 0 or more; from the wheels' axle to the camera |
| `rover_width_m` | 0.24 | above 0 |
| `side_margin_m` | 0.10 | 0 or more |
| `full_speed_m_s` | 0.5 | above 0; at speed 100 |
| `full_turn_deg_s` | 290 | above 0; turning on the spot at speed 100 |
| `turn_speed` | 20 | whole, 0 to 100 |
| `rover_protocol` | `websocket` | `websocket` or `http` |
| `command_interval_s` | 0.05 | above 0 |
| `reply_timeout_s` | 0.2 | above 0 |
| `decision_life_s` | 0.2 | above 0 |

## Project and model files

- `pyproject.toml` at the repo root, Python 3.13, managed with `uv` and a committed `uv.lock`. Tests run with `uv run pytest` from the repo root. The marker `model` is for tests that need the model files.
- `uv run python -m app.model_files` downloads Depth Anything V2 Small into `model_dir`: the weights, the model settings and the image processor settings, at one fixed revision. A second run changes nothing. A file that does not match its known SHA-256 is an error. `models/` is not in git.

## Fakes, `fakes/`

They follow the protocol of the real boards and stand in for them in tests and demos. All fake code is in this folder, and `app/` never imports it. Both are context managers, use free ports on `127.0.0.1`, and stop all their threads on exit. `http_url` is `http://127.0.0.1:<port>` without a slash at the end; `stream_url`, `latest_url` and `ws_url` are complete addresses.

`FakeCamera(images, fps=25, numbered=True)` in `fakes/camera.py` repeats a list of JPEG bytes. It takes a picture every `1/fps` seconds from the start, with or without a reader. The number counts the pictures taken, and picture `n` is `images[(n - 1) % len(images)]`. The clock is whole milliseconds since the start.

On the stream, each picture is a part with `Content-Type: image/jpeg`, `Content-Length` and the two `X-` headers. A reader gets the pictures in order; a slow one skips to the newest. The 2 seconds in the rule for `/latest` count from the start of the camera or from the last picture sent on the stream.

| Member | Meaning |
|---|---|
| `stream_url`, `latest_url` | The two addresses |
| `pause()`, `resume()` | No new pictures are taken, connections stay open; then again |
| `drop_connections()` | Closes open streams; new ones are accepted |
| `restart()` | Closes open streams, and the next picture has number 1 |
| `sent` | List of `(number, jpeg)` of every picture sent completely on the stream |

With `numbered=False`, there are no `X-` headers at all, like the old camera code. While one reader has the stream, a second one waits without getting data. `/latest` follows the rules in "Messages between laptop and rover".

`FakeRover(timeout_ms=300, websocket=True)` in `fakes/rover.py`.

| Member | Meaning |
|---|---|
| `http_url`, `ws_url` | The two addresses; with `websocket=False` nothing listens on `ws_url` |
| `motors` | `(left, right, by)` right now; starts as `(0, 0, "start")` |
| `received` | List of `(time, left, right, stop)` of every valid laptop command that arrives while the rover is not silent, from both links, also when it is refused or held; `time` is `time.monotonic()` |
| `go_silent()`, `speak()` | Takes connections, but sends nothing at all and throws away what arrives, over both links; then works again. Its motor timeout keeps running, without the message |
| `refuse(on)` | `/api/drive` answers `"ok":false` and sets the motors to 0, like the old auto mode; `POST /auto/stop` ends this |
| `drop_connections()` | Closes open WebSockets; new ones are accepted |
| `dashboard_stop()` | What the stop button on the dashboard does, with its 500 ms hold |
| `send_shadow(image, decision, scores, confidence)` | Sends one decision of the math model |

How the fake rover behaves:

- A WebSocket command is valid when it is a JSON object with `seq` (a whole number), `stop` (true or false), and `left` and `right` (whole numbers from -255 to 255, not text). Anything else is ignored: no reply, no entry in `received`, the link stays open, and the motor timeout does not start again.
- It sets `motors` and adds to `received` before it answers.
- With `"stop":true` the motors go to 0, whatever `left` and `right` say, and the reply has 0 and 0.
- When no valid command came for `timeout_ms` and the motors are not 0, it sets them to 0 with `by` `timeout` and sends that message once. This also covers commands over HTTP.
- During the 500 ms hold after `dashboard_stop()`, it answers a driving command with its real motor values (0 and 0) and `by` `dashboard`.
- One WebSocket link at a time: a new connection closes the old one.
- `GET /api/drive?l=<left>&r=<right>` answers status 200 with `{"ok":true,"left":l,"right":r}`, sets the motors with `by` `laptop`, and adds `(time, l, r, False)` to `received`. A refusal is status 200 with `{"ok":false}`. `POST /auto/stop` answers `{"ok":true}`. Any other path gives 404.

`python -m fakes --images <folder>` starts both on the fixed ports 8080, 8081, 8082 (camera stream, camera latest, rover HTTP) and 8083 (rover WebSocket), and prints the addresses.

## Video receiver, `app/video_receiver.py`

`VideoReceiver(url, on_image, now=time.time, silence_s=1.0)` with `start()` and `stop()`. It reads the stream in its own thread and calls `on_image(image)` for every image, in order.

- `Image.number` starts at 1 and goes up by 1 for each image handed out, also after a reconnect.
- An image whose `camera_number` is the same as the one before is not handed out, also when a reconnect lies between them. Images without a number are never treated as repeats. Missed images and a restarted camera need no extra message: `camera_number` shows them.
- A part without the `X-` headers gives `None` for both fields.
- An image that is cut off, has no valid length, or is larger than 1,000,000 bytes is never handed out; the receiver reconnects.
- When no complete image arrives for `silence_s`, or the connection ends or cannot be made, it connects again, and keeps trying at least once a second. A connection attempt gives up after 1 second, and it waits 0.2 seconds between attempts.
- An error in `on_image` does not end the receiver.
- `stop()` returns within 2 seconds, also while the camera is silent or cannot be reached. No image is handed out after it returns. A second `stop()` does nothing.

## Rover link, `app/rover_link.py`

`to_power(command, settings)` returns `(left, right)` in whole motor values, using the formula in Part 2 of the design. Each side becomes a percent, and is rounded to a whole motor value only at the end, with Python's `round`. Exactly 0 percent stays 0; any other percent gives at least `min_power`. `stop` gives `(0, 0)`. `swap_sides` exchanges left and right, and `forward_sign` is applied last. Speed and angle outside their limits are cut to the limit. A speed or angle that is not a number gives `(0, 0)`.

`RoverLink(settings, on_sent, on_shadow, on_motors, now=time.time)` with `start()` and `stop()`, in its own thread.

| Member | Meaning |
|---|---|
| `send(decision)` | Hands over the newest decision; returns at once and never queues |
| `connected` | True while the rover answers: the last command got a reply |
| `timeout_ms` | What the rover said in its newest `hello`. `None` before the first one, while the WebSocket is closed, and always with `http`. It does not depend on `connected` |

- It connects at `start()`, and sends the newest decision every 50 ms. A stop is repeated at the same rate.
- A stop that follows a driving command goes out at once. It does not wait for the open command before it.
- Before the first decision it sends nothing.
- When the newest decision is older than 200 ms, it sends a stop instead, as a decision with the same mode, `decided_by` `controller` and the reason `program_silent`, until a new decision arrives. The age counts from the last call of `send`, and every call counts as new, also with the same values.
- Apart from such a stop, one command is open at a time. Without a reply within 200 ms the result is `no_reply`, and the next command is the newest one. A reply belongs to the command with its `seq`; a late or unknown one is ignored.
- `on_sent(sent)` is called once for every command, with its result. `accepted`: the reply is from the laptop's command. `refused`: the rover answered `"ok":false`, or a `motors` reply with another `by` than `laptop`.
- `on_motors(left, right, by)` is called when the rover changed its motors by itself, with positive as forward after `forward_sign` and `swap_sides` are undone. `on_shadow(shadow_answer)` is called for each decision of the math model: `image` goes into `camera_number`, `scores` into left, centre and right, and `received_at` comes from `now`.
- An error in `on_sent`, `on_motors` or `on_shadow` does not end the link.
- A message that is not valid is ignored.
- With `websocket`, a connection on which commands were sent but no message came back for 1 second counts as lost. Otherwise a rover that lost its power would keep the old connection alive for many seconds.
- After a lost connection it connects again, and keeps trying at least once a second. A connection attempt gives up after 1 second, and it waits 0.2 seconds between attempts. While there is no connection, each command still gives `no_reply`.
- `stop()` sends a last stop to the rover when it can, and returns within 2 seconds. A second `stop()` does nothing.

New settings: `rover_protocol` is `websocket` (default) or `http`. `http` uses `/api/drive` with a connection for each command, for the rover's older code; it calls `POST /auto/stop` at the start and again after each refused command. `command_interval_s` is 0.05, `reply_timeout_s` is 0.2, `decision_life_s` is 0.2, all above 0.

## Controller, `app/controller.py`

`Controller(settings, on_drop, now=time.time)` has no thread and no network. Other threads call its inputs at any time. `main.py` calls `decide()` about every 20 ms and hands the result to the rover link. Nothing in it depends on how often `decide()` is called. Every input and output is safe to call from any thread at the same time. `on_drop` is called from the thread whose call ended the drop, and no lock is held during it.

| Input | When |
|---|---|
| `press_stop()` | STOP button or space |
| `choose_mode(mode)` | The person picks `manual` or `auto`. Returns `None`, or the reason why it was refused. Any other word raises `ValueError` |
| `person(speed, angle, presses)` | Every message of the web page, also when no key is held. `presses` counts how often a drive key went from up to down since the page was loaded. A key that repeats while it is held counts once |
| `image(received_at)` | Every image |
| `model(answer)` | Every `ModelAnswer` |
| `sent(sent)` | Every `Sent` from the rover link |
| `rover_moved(by)` | The rover changed its motors by itself |
| `rover_timeout(ms)` | What the rover said about its own timeout, or `None` when it is not connected |

| Output | Meaning |
|---|---|
| `decide()` | The `Decision` for right now |
| `state()` | A frozen `State(mode, reason, video_ok, rover_ok)`, defined in this file. `mode` and `reason` are those of the decision that `decide()` would give right now |
| `close()` | The program ends: an open drop is reported with `ended_at` `None` |
| `on_drop(drop)` | Called once for each finished drop |

**Modes**

- The start is `stopped` with the reason `program_start`. In `stopped`, every decision is `Command(0, 0, True)` with the reason of that stop. It is decided by `person` when the reason is `stop_pressed`, and by `controller` for every other reason.
- `press_stop()` goes to `stopped` from every mode, with the reason `stop_pressed`, also when it is already `stopped` for another reason. Nothing else changes the reason of a stop.
- `manual` can always be chosen. `auto` is refused with `rover_timeout_unknown` when the rover's timeout is not known, with `rover_timeout_long` when it is above `max_rover_timeout_ms`, and with `no_video` when the newest image is older than `max_image_age_s` or there is none. They are checked in this order. After a refusal nothing changes.
- Choosing the mode that is already active changes nothing. Any other choice starts the mode fresh: answers and problems from before do not count.

**Manual**

- After `manual` is chosen, the decision is `Command(0, 0, True)` by `controller` with the reason `waiting_for_key`, until `presses` is higher than its last value before the choice. A lower value than before means that the page was loaded again: the wait starts again from that value. When there was no message before the choice, the first message only sets the value. It is never a key press.
- Then the decision is the person's newest speed and angle, by `person`, with the reason `normal`. No key held is speed 0, angle 0, and not a stop.
- Speed is cut to -100 to 100, and angle to -90 to 90. In both modes, a speed or angle that is not a finite number counts as 0.

**Auto**

- The decision is the newest model answer, by `model`, with the reason `normal` and its `image_number`. Speed is cut to 0 to `auto_max_speed`, and angle to -90 to 90.
- Only answers whose image arrived after `auto` was chosen count. Until the first one, the decision is `Command(0, 0, True)` by `controller` with the reason `waiting_for_model`.
- A higher `presses` than in the message before switches to `manual`, and this press already counts, so the rover follows the person at once. The first message ever is never a key press. This switch is not a fresh start: running problems, their times and the sum below stay. Only the model's answers stop counting.
- Answers that are `blocked` without a break for more than `blocked_limit_s` (new setting, 5.0, above 0) go to `stopped` with the reason `blocked`. The time counts from `answered_at` of the first of them to now.

**Problems, in Manual and Auto**

| Problem | Begins when | Counts from | Reason | In |
|---|---|---|---|---|
| The page is silent | No `person` message for more than `page_silence_s` | The last message | `page_silent` | both |
| The rover is silent | No `accepted` command for more than 0.3 s | `replied_at` of the last accepted one | `rover_silent` | both |
| The image is too old | The image of the newest answer arrived more than `max_image_age_s` ago | `image_received_at` of that answer | `image_too_old` | Auto |

- Without such an event since the mode was chosen, the time counts from the choice.
- While a problem lasts, the decision is `Command(0, 0, True)` by `controller` with its reason. With several at once, the order of the table decides. A problem's reason comes before `waiting_for_key` and `waiting_for_model`.
- When it ends in time, driving continues by itself. In Manual this needs no new key press.
- A problem that lasts more than `restart_limit_s`, counted as in the table, goes to `stopped` with its reason. This comes before `repeated_drops`: a single problem over the limit always stops with its own reason. When two are over the limit, the one that passed it first decides, and the order of the table when they are equal.
- The time of a problem runs from its "Counts from" moment to the event that ends it, so every problem counts at least its "Begins when" time. A gap that never became a problem counts nothing. When these times inside the last `drop_window_s` add up to more than `restart_limit_s`, the mode goes to `stopped` with the reason `repeated_drops`. Time with two problems counts once. Choosing a mode starts this sum from zero.
- A gap is judged when the event that ends it arrives, not only in `decide()`. A gap that is already over when `decide()` runs still counts: for the stop after `restart_limit_s`, for the sum and for the drop record.

**At once to `stopped`, from Manual and Auto**

- A `refused` command that was sent after the mode was chosen: `rover_refused`.
- `rover_moved("dashboard")`: `dashboard_stop`. `rover_moved` with any other value changes nothing.
- In Auto, a rover timeout above the limit: `rover_timeout_long`. `None` changes nothing, because a lost link is covered by `rover_silent`.

**Drops**

Drops are watched in every mode, also in `stopped`. Video is lost when the newest image is older than `max_image_age_s`. Commands are lost when the last accepted command is older than 0.3 s. Neither counts before the first image or the first accepted command since the program started.

- `close()` is called when the program ends. After it, no drop is reported any more.
- When two `decide()` calls are more than `restart_limit_s` apart in Manual or Auto, counted from the choice of the mode at the earliest, the mode goes to `stopped` with the reason `program_silent`. So after a freeze or after the laptop's sleep, the rover never drives on by itself.
- A drop starts when one of them is lost; `started_at` is the last good moment of the first one. It ends when both are good again; `ended_at` is the moment of the event that did this.
- `lost` is `both` when both were lost at any time in it. `action` is `stopped` when the mode went to `stopped` during it because of `rover_silent`, `image_too_old` or `repeated_drops`, and `continued` otherwise.

`state()`: `video_ok` and `rover_ok` are true when there was an image or an accepted command and it is not lost.

## Web page, `app/web.py` and `app/page/`

`create_app(controller, newest_image, warning)` returns the FastAPI app. `controller` has `person`, `press_stop`, `choose_mode` and `state` of the controller. `newest_image()` returns the newest `Image` or `None`. `warning()` returns `None`, `disk_full` or `write_failed`.

**Addresses**

| Address | What it does |
|---|---|
| `GET /` | The page, `app/page/index.html`. Its other files come from the same folder, under `/page/` |
| WebSocket `/ws` | Commands from the page, state to the page |
| WebSocket `/video` | Each new image as one binary message with the JPEG bytes, looked for every 10 ms. A new connection gets the newest image at once, if there is one. An image is new when it is another `Image` object than the last one sent. A slow reader gets the newest one and misses the ones between |

**Messages on `/ws`**

| From | Message | What happens |
|---|---|---|
| Page | `{"type":"drive","speed":40.5,"angle":-12,"presses":3}` every 50 ms | `controller.person(speed, angle, presses)` |
| Page | `{"type":"stop"}` | `controller.press_stop()` |
| Page | `{"type":"mode","mode":"manual"}`, or `auto` | `controller.choose_mode(mode)`. When it returns a reason, the page gets `{"type":"refused","reason":"no_video"}` at once |
| Server | `{"type":"state","mode","reason","video_ok","rover_ok","warning","speed"}` | Every 100 ms, and at once after a connect |

- A message that is not valid is ignored, and the connection stays open: a binary message, wrong JSON, an unknown type or mode, a missing field, a speed or angle that is not a finite number or is too large for one, `presses` that is not a whole number from 0. True and false are not numbers.
- **Only this laptop, and only our own page.** A web page from the internet could otherwise open `ws://127.0.0.1` in the same browser and drive the rover. So every request must have a `Host` of `127.0.0.1` or `localhost`, with any port, and each WebSocket also an `Origin` that is exactly `http://` and that `Host`. Anything else is refused with 403, before it is accepted; a refused page also does not push out the page that drives. The program binds to 127.0.0.1 only.
- **One page drives.** A new `/ws` connection takes over. From the moment the new one is accepted, no message of the old one counts. The old one is closed with code 4001.
- A page that goes away changes nothing by itself; the controller notices the silence.

**Driving with the keyboard**

| Keys (`event.code`) | Effect while held |
|---|---|
| `KeyW`, `ArrowUp` | Forward: speed goes up, 0 to 100 in 1.5 s |
| `KeyS`, `ArrowDown` | Back: a positive speed first falls at 100 in 0.3 s, then it goes to -100 in 1.5 s |
| `KeyA`, `ArrowLeft` / `KeyD`, `ArrowRight` | Steers left / right |
| `Space` | STOP |

- Forward while the speed is negative brakes in the same way. Without forward or back, or with both at once, the speed goes to 0 at 100 in 0.3 s.
- Steering goes from 0 to full in 0.5 s and back to 0 in the same time, with the smooth rule `applySmoothSteer` from carphysics2d. Its MIT copyright note stays with it. Left and right together are straight.
- While forward or back is held, or the speed is 30 or more in either direction, the page sends that speed, and `angle` goes to 40 at full steering, never more. So the inner wheel slows down but never turns backwards at speed.
- "Speed" in the line above is the speed from forward and back.
- Otherwise, with left or right held, the rover turns on the spot: `angle` is 90 or -90, and the speed that is sent is 30 times the steering's size.
- In every other case it sends the speed, and an `angle` of 40 times the steering. So a turn on the spot ends at once when its key goes up.
- The sign of `angle` is the sign of the steering, not of the key. With speed 0 the `angle` is 0.
- `presses` starts at 0 when the page loads, and counts each time one of the eight drive keys goes from up to down. A repeat of a held key does not count. `Space` does not count.
- All keys count as released, and speed and steering are 0 at once, not slowly: when the window loses focus, when the page is hidden, at STOP, when a mode is chosen, and when `Meta`, `Control` or `Alt` goes down, because the browser then misses the release of other keys. A key that is still held after that does nothing until it is pressed again.
- In Auto, the page also sends `stop` when the window loses focus or the page is hidden, because the keyboard then no longer reaches it. Auto counts from the click on its button, not only from the next state.
- **STOP always works.** `Space` is STOP also while other keys are held, with or without `Meta`, `Control` or `Alt`. Without a connection the page remembers the STOP and sends it as the first message when the connection is back. A page that was closed with 4001 connects again at once for a STOP, and then it is the page that drives.
- The page has no context menu. A right click lets go of all keys, because a menu can hide the release of a key.
- Other keys together with `Meta`, `Control` or `Alt` are not drive keys. Our keys never scroll the page and never press a button that has the focus.
- The rates use the real time between two steps, and a step of more than 0.1 s counts as 0.1 s.

**On the screen**

| Element | Content |
|---|---|
| `canvas#video` | The newest image, filling the window with its shape kept. What does not fit is cut off at the top only, because the bottom shows the floor right in front of the rover. No page scroll from 1024x640 up |
| `#no-video` | "No video", large over the picture; visible only while `video_ok` is false |
| `#arrow-up`, `#arrow-down`, `#arrow-left`, `#arrow-right` | Arrow icons (inline SVG), visible only while a key of that direction is held |
| `#speed` | The speed bar: `role="meter"`, `aria-valuemin` -100, `aria-valuemax` 100, `aria-valuenow` the whole speed that is sent |
| `button#manual`, `button#auto`, `button#stop` | The only buttons. `aria-pressed` is `true` on the active mode. STOP is the largest and red |
| `#camera`, `#rover` | Name and state; `data-ok` is `true` or `false` |
| `#status` | One sentence from the table below |
| `#message` | The reason of a refused mode, for 5 seconds or until the next choice |
| `#warning` | The recorder's warning; visible only while there is one |
| `#offline` | Visible only without a connection on `/ws` |

There is no steering bar and nothing to click for driving. No text is smaller than 14 px. Everything lies over the edges of the video, so the middle of the picture stays free; only `#no-video` is in the middle.

| Mode and reason | `#status` |
|---|---|
| `normal` in Manual / in Auto | "Manual: you drive." / "Auto: the model drives." |
| `waiting_for_key` | "Manual: press a drive key." |
| `waiting_for_model` | "Auto: waiting for the model." |
| Stopped, `program_start` | "Stopped. Choose a mode." |
| Stopped, `stop_pressed` | "Stopped by you." |
| Stopped, another reason | "Stopped: " and the cause |
| Manual or Auto with a cause | "Waiting: " and the cause |

| Reason | Cause |
|---|---|
| `page_silent` | "this page was silent." |
| `rover_silent` | "the rover does not answer." |
| `image_too_old` | "the video or the model is too slow." |
| `repeated_drops` | "the connection dropped too often." |
| `rover_refused` | "the rover refused a command." |
| `dashboard_stop` | "somebody pressed stop on the rover's page." |
| `rover_timeout_long` | "the rover's own stop time is too long." |
| `blocked` | "no free way was found." |
| `program_silent` | "the program was too slow." |

| Element | When | Text |
|---|---|---|
| `#message` | `rover_timeout_unknown` | "Auto is not possible: the rover did not say its stop time." |
| `#message` | `rover_timeout_long` | "Auto is not possible: the rover's own stop time is too long." |
| `#message` | `no_video` | "Auto is not possible: there is no video." |
| `#warning` | `disk_full` | "The disk is nearly full. Images are not saved." |
| `#warning` | `write_failed` | "Recording failed. Some data is not saved." |
| `#offline` | No connection | "No connection to the program." |
| `#offline` | Closed with 4001 | "This page was opened somewhere else. Reload to drive here." |

- A connection without a state message for 1 second counts as lost: the page closes it and connects again.
- After a lost connection the page tries again every 0.5 s, on `/ws` and on `/video`. After a close with 4001 it does not try again by itself.
- While `/ws` is not connected, all keys count as released. After the connection is back, a key that is still held does nothing until it is pressed again.
- The page works without internet: no outside fonts, scripts or styles.

## Recorder, `app/recorder.py`

`Recorder(settings, now=time.time, free_bytes=None)` writes one drive: a new folder in `recordings_dir` with `images/` and `drive.db`. The tables and their exact columns are in [DB_DESIGN.md](DB_DESIGN.md).

| Member | Meaning |
|---|---|
| `start()` | Makes the folder and the database. An error here is raised, so the program can say it before driving |
| `image(image)`, `sent(sent)`, `model(answer)`, `shadow(answer)`, `drop(drop)` | Save one thing of the shared types |
| `rover_moved(left, right, by)` | Saves a motor change that the rover made by itself, with the time from `now` |
| `stop()` | Writes everything that still waits, closes the database, ends the recorder's thread, and returns. A second `stop()` does nothing |
| `folder` | The folder of this drive as a `Path`, after `start()` |
| `warning` | `None`, `disk_full` or `write_failed` |

- The folder's name is the local start time from the laptop's real clock, not from `now`, like `2026-12-17_21-30-05`. `now` is used only for `rover_moved`. When it exists already, `-2`, `-3` and so on is added. Missing parent folders are made.
- The saving calls return at once, from any thread, also while the disk is slow. One thread of the recorder writes everything in the order of the calls. Each thing is written at once in its own transaction, with no batching.
- An image is the file `images/NNNNNN.jpg`, where NNNNNN is the image's `number` with six digits or more, with exactly the bytes that came in. `file` in its row is that path, relative to the drive's folder. The file is complete before its row is written. A file that exists already is never overwritten; this counts as a failed write.
- When less than `min_free_gb` (1 GB is 1,000,000,000 bytes) is free, images are not saved: their row has `file` NULL, and `warning` is `disk_full`. All other rows are still written. When there is space again, images are saved again and this warning ends. `free_bytes(folder)` returns the free space; without it, the recorder asks the disk. It is asked once before every image, in the recorder's thread, and never in `start()`.
- When a write fails, the recorder goes on with the next thing, and `warning` is `write_failed` until the end. When only the image's file fails, its row is still written with `file` NULL. `write_failed` comes before `disk_full`.
- Calls before `start()` or after `stop()` are ignored.

## Compressing, `app/compress.py`

| Function | Does |
|---|---|
| `compress_drive(folder)` | Turns every JPEG of one drive into JPEG XL and returns `(done, kept)`: how many are now `.jxl` from this call, and how many stay JPEG. Rows with `file` NULL are not counted |
| `compress_all(recordings_dir, on_drive=None)` | Does it for every folder in it that has a `drive.db`, sorted by folder name; calls `on_drive(folder, done, kept)` after each one that worked. A drive that fails does not stop the others. A missing `recordings_dir` is fine |
| `read_image(folder, file)` | The original JPEG bytes of an image, for a `file` that ends in `.jpg` or in `.jxl`. A path that is not a file directly in the drive's `images/` folder raises `ValueError` |

- For each `images/NNN.jpg`: write `images/NNN.jxl`, read it back from the disk, turn it back into the JPEG and compare all bytes. Only when they are equal, `file` in its row becomes the `.jxl` path, and after that the JPEG is deleted. Images may share one database change in groups of up to 100; then all their JPEGs are deleted after it. The `.jxl` is flushed with `os.fsync` before the change, and the database is opened with `synchronous=FULL`, so a power cut loses nothing either. It uses `jpegxl_encode_jpeg` and `jpegxl_decode_jpeg` of `imagecodecs`.
- An image that cannot be turned into JPEG XL, or that does not come back exactly, stays as it is, with no `.jxl` beside it.
- It can be interrupted at any moment and run again: no image is ever lost, the database never names a file that does not exist, and the next run finishes the work and leaves no half files behind.
- When a row names a JPEG that is missing, the `.jxl` beside it is the only copy. It is never deleted, and the row then names it, when it can be turned back into a JPEG.
- It holds the database alone from the first step to the last. A drive that is still being recorded or compressed by another program raises `sqlite3.OperationalError`, and nothing of it changes.
- A folder that is already done is fast, because nothing is compressed twice.
- It uses all processor cores with a thread pool in the same process, never with child processes. It calls the two functions through the module, as `imagecodecs.jpegxl_encode_jpeg(...)`, and deletes files in the same process.
- `python -m app.compress` does it for the `recordings_dir` of the settings and prints one line for each drive.

## Model, `app/depth.py`, `app/metres.py`, `app/steering.py`, `app/model.py`

Four parts, each replaceable alone. `x` is metres straight ahead of the camera, `y` is metres to the right.

| Part | Does |
|---|---|
| `DepthModel(settings)` in `depth.py` | `look(jpeg)` returns a float32 array of 518 rows and 686 columns with the model's own values: larger is nearer. Bytes that are not an image raise `ValueError`. It uses only local files, and Apple's GPU when there is one |
| `Floor(settings)` in `metres.py` | `points(near)` takes such an array of any size and returns an array of shape (n, 2) with the `x` and `y` of every obstacle, or `None` when the floor does not fit. No obstacle gives shape (0, 2). It does not change `near` |
| `Steering(settings)` in `steering.py` | `decide(points, at)` returns `(speed, angle, blocked)`; `at` is the time of the image in seconds. `reset()` forgets everything |
| `Model(settings, on_answer, depth, now=time.time)` in `model.py` | The thread that joins them. `depth` is a `DepthModel` or anything else with `look` |

New settings: `floor_bottom_m` 0.25 and `floor_line_m` 0.50 (above 0, bottom below line, and the message names both), `camera_view_deg` 54 (above 0, below 180), `rover_width_m` 0.24 (above 0), `side_margin_m` 0.10 (0 or more), `camera_ahead_m` 0.10 (0 or more; from the wheels' axle to the camera), `full_speed_m_s` 0.5 (above 0), `full_turn_deg_s` 290 (above 0), `turn_speed` 20 (whole, 0 to 100). All but the last may be whole or decimal. They are guesses until somebody measures them on the rover.

**`Floor.points`**

1. The distance of the floor: `floor_bottom_m` is measured on the floor from below the lens to the bottom edge of the picture, `floor_line_m` to the line at three quarters of its height. `1 / distance` is a straight line over the height of the picture, so these two give it for every row. It is zero at the horizon. Row `r` of `H` rows is at `(r + 0.5) / H` of the height.
2. The fit: for the rows from 72% to 98% of the height, take the median of the middle 60% of the columns. Find `scale` and `shift` so that `scale * near + shift` fits the known `1 / distance` of these rows with the least sum of absolute errors. Then `x = 1 / (scale * near + shift)` for every pixel, cut to 0.05 to 10 m.
3. The floor does not fit when any value of the picture is not a finite number, all these rows have the same value, `scale` is not above 0, or the median over these rows of `|scale * near + shift - 1 / distance| / (1 / distance)` is above 0.05. The result is `None`.
4. A pixel is an obstacle when it is nearer than 0.8 times the floor of its row. Rows at or above the horizon have no floor, so there every pixel nearer than 3 m counts. Only rows from 12% of the height above the horizon down to 93% of the height are looked at.
5. The picture is cut into 40 vertical strips. They are equally wide, or differ by one pixel when the width cannot be divided by 40. A strip has an obstacle when at least 3% of its looked-at pixels are obstacles. Its `x` is the 3rd percentile over the strip, where pixels that are not obstacles count as far away: the pixel at place `floor(0.03 * (count - 1))` of the sorted strip, never a value between two pixels. `y = x * t`, where `t` for strip `q` (0 to 39, left to right) is `(2 * (q + 0.5) / 40 - 1) * tan(camera_view_deg / 2)`. Only `x` below 3 m is given.

**`Steering.decide`**

In all steps, `turn_speed` means the smaller of `turn_speed` and `auto_max_speed`.

1. Obstacles of the last 2 seconds are kept. Before each decision they are moved to where they now are relative to the rover. With `dt` the seconds since the last decision, and `forward` and `turn` the wheel values of the last answer (blocked: `forward` 0, `turn` plus or minus `turn_speed`), the rover drove `forward / 100 * full_speed_m_s * dt` metres straight ahead and then turned `turn / 100 * full_turn_deg_s * dt` degrees, to the right when positive, around the middle of its axle at `(-camera_ahead_m, 0)`. So `x` gets smaller, and a right turn moves a point ahead to the left. After a gap of more than 1 second, or when time goes backwards, everything is forgotten, also the steering direction and being blocked.
2. For 41 directions, evenly in degrees from the left to the right edge of the view, the open distance is the smallest distance along that direction of all obstacles whose distance sideways from the line is below `rover_width_m / 2 + side_margin_m`. Obstacles more than 2 cm behind the camera along that direction do not count. The most is 3 m.
3. When no direction is open for at least 0.5 m, or `points` is `None`, the rover is blocked. It turns on the spot to the side with the larger mean open distance, to the right when they are equal: `(turn_speed, 90 or -90, True)`. The left side is the 20 directions left of straight ahead, the right side the 20 on the right. It keeps this side until straight ahead is open for more than 0.9 m and `points` is not `None`. The steering direction is then 0.
4. Otherwise it takes, of the directions that are open for at least 0.5 m, the one with the best `open / 3 - 0.12 * |direction| / edge - 0.15 * |direction - steering| / edge`, where `edge` is half the view. The steering direction moves 35% of the way to it.
5. `turn = turn_speed * steering / edge`. `forward` is `auto_max_speed` times `(open - 0.35) / 1.15`, cut to 0 to 1, with the open distance in the steering direction, taken in a straight line between the two nearest directions, and at most `auto_max_speed - |turn|`.
6. The answer is `speed = forward + |turn|` and `angle = 90 * turn / speed`, cut to -90 to 90, not blocked. With the formula of the rover link this gives exactly this `forward` and `turn` on the wheels. With a speed of 0 the angle is 0.

**`Model`**

- `start()` returns at once. `stop()` ends the thread within 2 seconds, also while `look` hangs. A second `stop()`, or one without `start()`, does nothing.
- `active(on)`: it works only while it is on, and it starts switched off. Switching it on calls `reset()` of the steering and forgets waiting images. Switching it on again while it is on does nothing.
- `image(image)` never waits. Only the newest waiting image is kept; older ones are skipped.
- `on_answer(ModelAnswer)` is called from its thread, for each image it worked on. `at` of the steering is `image.received_at`, `answered_at` comes from `now`, and `took_ms` is the time from the start of the work on this image to the answer. After `active(False)` returns, no answer for an earlier image is handed out.
- An image that raises an error is skipped without an answer, and the next one is used. An error in `on_answer` does not end the thread.

**`DepthModel`**

- The constructor loads the model from `model_dir` and looks once at an empty picture, so the first real answer is not slow. A missing file raises `FileNotFoundError` with `python -m app.model_files` in the message. It never uses the internet.
- The input is the picture resized to 686x518 with the image processor settings of the model, for any size and shape of picture.

## The program, `app/main.py`

`uv run python -m app.main [--settings rover.toml] [--port 8000] [--no-browser]` starts everything. It joins the parts and holds no driving rule of its own.

**`Program(settings, depth=None, port=8000, say=print)`** in `app/program.py`, with `start()` and `stop()`, so a test can run it. `depth` replaces the depth model. `port=0` takes a free port. `url` is `http://127.0.0.1:<port>/`, valid after `start()`. `recorder`, `controller` and `link` can be read. `say` gets each line for the person.

| From | To, in this order |
|---|---|
| Video receiver: each image | Recorder, controller (`image`), model, web page (the newest image) |
| Model: each answer | Controller (`model`), recorder |
| Rover link: each `Sent` | Controller, recorder |
| Rover link: the rover's own motor changes | Controller (`rover_moved`), recorder |
| Rover link: each math model decision | Recorder only |
| Controller: each drop | Recorder |
| Recorder: `warning` | Web page |

- Each receiver in the table is called on its own: an error in one is logged and does not keep the others from being called.
- **The loop** runs every 20 ms. One round, in this order: `controller.rover_timeout(link.timeout_ms)`, `controller.decide()` (looked up on the controller in each round), `link.send(decision)`, `model.active(decision.mode == "auto")`. An error in a round is logged and does not end the loop; the rover link's own 200 ms rule then stops the rover. The loop holds no lock during a round, and no callback takes a lock of the `Program`.
- The loop also compares `controller.state()` with the last one, and says `Camera found.`, `Camera lost.`, `Rover found.` or `Rover lost.` when `video_ok` or `rover_ok` changes.

**One clock, `app/clock.py`**

`steady_clock()` returns the function that every part gets as its `now`: the laptop's time at the start plus the seconds since then. A change of the laptop's clock cannot disturb a drive. The seconds go on while the laptop sleeps: `time.clock_gettime` with `CLOCK_MONOTONIC` on macOS and `CLOCK_BOOTTIME` on Linux. `time.monotonic()` stands still during sleep on both, so after opening the lid an old picture would count as fresh; it is only used where neither of the two exists.

**The depth model**

- `app.depth` is imported, and `DepthModel(settings)` is made, only in a thread of its own, because both take seconds. The `Model` is made and started after that. Until then, and for ever when loading fails, images go to no model and nobody calls `active()`. When loading fails, one line says why, and Manual works.
- Auto chosen before that shows `waiting_for_model`, and the controller stops it after 1 second. The person chooses Auto again. `say` tells when the model is ready: `Model ready.`
- With `depth` given, the `Model` is made in `start()`.
- The check at the start is only: each name in `model_files.FILES` is a file in `REPO_ROOT / settings.model_dir`. It downloads nothing and does not import `app.depth`.

**Start and stop**

- `start()`: take the port with `socket.create_server(("127.0.0.1", port))` and hand this socket to the web server, check the model files (not when `depth` is given), start the recorder, rover link, video, loop, web page, loading of the model. An error in any step ends everything that was started and is raised again. An error in the first three steps comes before anything is sent to the rover, and a taken port or missing model files also before a folder is made.
- `stop()`: loop, controller (`close()`), rover link (it sends the last stop), web page (at most 2 seconds, then it goes on), video, model, recorder. An error in one of them is logged and does not keep the others from ending. It returns within 8 seconds when the disk keeps up; the recorder is always waited for. A second `stop()`, or one without `start()`, does nothing.
- The web server compresses no WebSocket messages (`ws_per_message_deflate=False`), because a JPEG does not get smaller.

**The speed bar in Auto**

`State` in `app/controller.py` has a fifth field, `speed`, 0 by default: the speed of the command that `decide()` would give right now, 0 for a stop. The state message of the web server carries it as `"speed"`. In Auto the bar shows this speed; in every other mode it shows the speed that the page sends.

**On the command line, `app/main.py`**

- It reads the settings from `--settings`, or from `rover.toml` in the repo root when that file exists, or takes the defaults.
- It starts the program, prints the address of the page, and opens it in the browser. `--no-browser` leaves the browser out. Then it finishes compressing older drives in a daemon thread; a drive in use is skipped.
- A wrong setting, a settings file that does not exist, a taken port, missing model files or a folder that cannot be made: one clear sentence, no traceback, exit code 1. The sentence for the port names the port and says that another copy may be running. The one for the model files names `python -m app.model_files`.
- One handler for `SIGINT`, `SIGTERM` and, where it exists, `SIGHUP` only sets an event, and the main thread waits for it. Everything after `start()` is inside `try` and `finally` with `program.stop()`. While `stop()` runs, more signals do nothing.
- After `stop()`, it waits for the background compressing, then compresses the drive that just ended, says one line about the result, and ends with exit code 0. An error in it is one line, and the exit code stays 0. A signal during the compressing ends the program at once with `os._exit(130)`; the next start finishes the work.
- Every printed line is flushed at once.
- `rover.example.toml` in the repo root shows the settings that people change on the day, each with one line of explanation, with the default values.

## Comparing the two models, `app/compare.py`

`uv run python -m app.compare [drive folder]` compares, for one recorded drive, our model with the math model that runs in shadow on the rover. Without a folder it takes the drive folder with the highest name in `recordings_dir`, with the settings from `rover.toml` in the repo root when that file exists, else the defaults. It writes `comparison.md` into the drive's folder, and prints its path and the sentence "Both models judged ..." (or the sentence for no pairs).

**Pairs.** A pair is one picture that both models judged: a row of `shadow_answers` and a row of `model_answers` whose images have the same `camera_number`. Images without a camera number, and answers without a partner, are not pairs. When one model answered the same picture more than once, its first answer counts: the one with the lowest `id`.

**Our answer as a word.** `blocked` when `blocked` is true; otherwise `left` when the angle is below -15, `right` when it is above 15, and `forward` in between, so that it can be put beside the math model's word. 15 is the constant `TURN_DEG`, a float.

`compare(folder)` takes a `Path` and returns a `Comparison` with these fields:

| Field | Meaning |
|---|---|
| `pairs` | The number of pairs |
| `same` | Pairs where both words are the same |
| `table` | A dict from (math model's word, our word) to the number of pairs, for all 16 combinations, 0 included |
| `ours_only`, `shadow_only` | The number of answers of one model whose picture the other did not judge, every answer counted, also our answers on images without a camera number |
| `our_median_ms` | Median of `took_ms` of all our answers, `None` without answers |
| `different` | All pairs whose words differ, as a list of `Difference`, by rising camera number, with the fields `camera_number`, `shadow` (the math model's word), `ours` (our word), `angle` (ours), `confidence` (the math model's) and `file` (the image's) |

- A drive without pairs is no error: the numbers are 0, and the report says that the models never judged the same picture, and why this happens: our model only works in Auto.
- A folder without `drive.db`, or a database that cannot be read, raises `ValueError` with the folder in the message, and never makes a file. The command then prints this one line and ends with exit code 1.
- The database is opened read only (`mode=ro`), so a drive that is still being recorded can be compared.

`write_report(folder)` runs `compare`, writes `comparison.md` into the folder and returns its `Path`.

**The report, `comparison.md`.** Plain sentences and tables, readable without the program:

1. Title with the drive's folder name, and one sentence: "Both models judged N pictures. They agreed on M of them (P%)." P is a whole number, rounded. Without pairs, this sentence is instead: "The two models never judged the same picture. Our model only works in Auto, so drive in Auto to compare them."
2. The 4x4 table: rows the math model's word, columns ours, in the order left, forward, right, blocked.
3. How fast our model was: the median in whole milliseconds, like `90 ms`, and how many answers had no partner on each side.
4. The first 30 differences, by rising camera number, each with a Markdown link to its image, like `[000002](images/000002.jpg)`, the two words, our angle and the math model's confidence. Only these links point at `images/`.
5. The sentence: "This says how often the two models agree, not which one is right. For that, look at the pictures."
