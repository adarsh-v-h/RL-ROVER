# Pipeline Design

How the laptop turns camera images into drive commands. The picture is in [pipeline_flow.html](pipeline_flow.html).

## Structure

The laptop software starts as one Python program in `app/`. It is split into containers later, so `brain/`, `backend/` and `frontend/` stay as they are until then.

| Part | File in `app/` | Job | Moves to |
|---|---|---|---|
| 1. Video receiver | `video_receiver.py` | Reads the camera stream and hands out images | `backend/` |
| 2. Rover link | `rover_link.py` | Sends drive commands to the rover | `backend/` |
| 3. Controller | `controller.py` | Picks who drives and applies the stop rules | `backend/` |
| 4. Web page | `web.py`, `page/` | Shows the video and takes the person's controls | `backend/`, `frontend/` |
| 5. Model | `model.py` | Looks at one image and answers with speed and angle | `brain/` |
| 6. Recorder | `recorder.py`, `compress.py` | Saves images, decisions, rover replies and shadow decisions | `backend/` |

Rules that keep the later split cheap:

- Parts never call each other. Only `main.py` connects them.
- Parts pass only two things: an image and a drive command.
- When the model moves to its own container, only its connection in `main.py` changes.

## Part 1: Video receiver

**Input:** `http://192.168.4.50/stream`, 320x240 JPEG at 20-25 images a second.

**Output:** one image record.

| Field | Meaning |
|---|---|
| `number` | Goes up by 1 for each image; links a decision to the image it used |
| `received_at` | When the image reached the laptop; Wi-Fi delay is not included |
| `camera_number` | The number the camera gave the image; empty when the camera sends none |
| `captured_ms` | The camera's own clock when it took the picture; empty when the camera sends none |
| `jpeg` | The original JPEG bytes, never changed |

**Behaviour**

- It is the only viewer of the stream, because the stream serves one viewer at a time. The model, web page and recorder all get their images from it. The rover's math model needs its own address (see Shadow mode), and the rover's dashboard uses that address too.
- It reads all the time, so old images never queue up while the model is busy.
- Each reader goes at its own speed: the model takes the newest image when it is free, the web page and the recorder take every image.
- Each image in the stream comes after its size, so the receiver reads the size and then exactly that many bytes.
- If no image arrives for 1 second, it reconnects and keeps trying.
- There is no separate health check. Arriving images show that the camera works, and replies to drive commands show that the Dev Board works.

**Camera format:** the camera should give JPEG directly, which is faster. If that does not start, its code goes back to the current way, RGB565 turned into JPEG in software.

**Image orientation:** the OV3660 sensor gives an upside-down image by default. The camera code must turn it (`set_vflip`), so that both models and the person see the same correct image. We check this with a sheet of text in front of the camera.

**Numbers from the camera**

The camera sends two extra lines before each image, `X-Image-Number` and `X-Captured-Ms`. The number shows how many images were missed. The clock shows when images arrive later than usual; at first it is only saved.

| The receiver sees | It does |
|---|---|
| The next number | Normal |
| A jump, 1842 to 1845 | Records that 2 images were missed |
| The same number again | Ignores the repeat |
| A smaller number | Records that the camera restarted |
| No number | Works as before |

Our own `number` stays, because the camera starts again from 1 after a restart.

**Why the JPEG is shared as it is**

The model decodes the JPEG into its own new tensor, so the original stays intact for the others. The recorder and the web page use the JPEG directly. A 224x224 tensor is about 600 KB and the JPEG is about 8 KB, so the JPEG is also the cheaper one to store and send.

**Threads**

- The receiver, the recorder and the model each run in their own thread.
- Python runs the code of one thread at a time, but releases that lock while a thread waits for the network or disk, and during most of the heavy work inside PyTorch and OpenCV.
- If a test shows that the model delays the drive commands, the model moves to its own process. That gives it real parallel running and is also the first step to its own container.
- Saving never blocks driving, because the recorder writes in its own thread.

**Testing without the rover:** a fake camera serves saved images in the same stream format.

## Part 2: Rover link

**Input:** one drive command: speed (-100 to 100), angle (-90 to 90) and stop.

**Output:** the result of each command, for the web page and the recorder.

**From speed and angle to motor power**

1. For a right turn, `left = speed` and `right = speed x (1 - 2 x angle / 90)`. A left turn is the mirror image.
2. Each percent becomes motor power: 0 stays 0, and 1-100 becomes `65 + 1.25 x percent`, up to 190. Below that range the wheels may not move. The range comes from the rover dashboard's slider and is replaced by measured values.
3. Positive always means forward. The rover's code of 18 December 2026 has this reversed, so we correct it in one place there, in the function that sets the motor pins. The sides and the power range are settings in one file, and a short drive test confirms them.

Example: speed 30 and angle 30 give left 30% and right 10%, which is motor power 102 and 78.

**Sending**

- It sends to `GET http://192.168.4.1/api/drive?l=102&r=78`. Manual and automatic driving use the same link.
- It repeats the newest command every 50 ms, because the rover stops by itself when it hears nothing. The rate is a starting value.
- It stops the rover when the controller gives it no new command for 200 ms, so a crash inside our program cannot leave the rover driving.
- In Stopped it keeps sending stop every 50 ms.
- It sends one command at a time and never queues. If there is no reply in 200 ms, the command counts as lost and the newest one is sent.
- Stop is motor power 0 for both wheels, sent without waiting for the next 50 ms turn.
- With the rover's older code, it calls `POST /auto/stop` at the start and after each refused command, so the rover's own auto mode does not refuse our commands. With our code it never calls it, because there it counts as a stop on the dashboard.

**Results**

| Reply | Meaning |
|---|---|
| `ok: true` with `left` and `right` | Accepted; these are the motor values the rover set |
| `ok: false` | Refused; the rover's own auto mode is on |
| No reply | The connection is lost |

**Proof of who moved the rover**

The recorder saves every command we send and every reply, with the time of each. That shows what we asked for and what the rover accepted. The current link does not report when the rover changes its motors by itself, for example after its own timeout or a press on its dashboard. The robotics team is asked to report the motor values and who set them.

**Planned change:** the current link opens a new connection for each command. A WebSocket keeps one connection open. We write it ourselves in the rover's final code, and `/api/drive` works until then. Only `rover_link.py` changes on the laptop.

**Testing without the rover:** a fake rover accepts commands, writes them down, and can refuse or stay silent.

## Part 3: Controller

**Input:** the person's command from the web page, the model's answer, and the result of each sent command.

**Output to the rover link:** speed, angle and stop. The shape is the same for the person and the model.

**Output to the recorder:** the same command, plus who decided (`person`, `model` or `controller`), a fixed reason label written by the controller, and the image number when the model decided. The model is never asked to explain itself.

**Modes**

| Mode | Who drives |
|---|---|
| Stopped | Nobody; the program always starts here |
| Manual | The person |
| Auto | The model |

**Rules**

1. STOP goes to Stopped from any mode. To leave Stopped, a person picks a mode again. In Manual, the rover then moves only after a new key press; a key that was already held does not count.
2. Pressing a drive key in Auto switches to Manual, and it stays there.
3. The page sends its command every 50 ms, also when no key is held. If it sends nothing for 300 ms, the rover stops. This also holds in Auto, because without the page nobody can press STOP.
4. In Auto, stop when the image behind the newest model answer is older than 500 ms. This covers lost video and a stuck model.
5. After a problem shorter than 1 second, driving continues by itself. After a longer one, the mode becomes Stopped. The time counts from the last good image or the last accepted command.
6. More than 1 second of problems within 5 seconds also goes to Stopped. This covers weak Wi-Fi with many short drops.
7. A refused command goes to Stopped at once.
8. Auto is limited to 40% speed and never drives backwards, because the rover has no distance sensor and the camera looks forward only. It may turn on the spot.
9. Auto stays off until the rover says that its own motor timeout is 300 ms or less. It says this when the WebSocket connects. With a longer timeout, the rover keeps driving blind through every short drop.
10. Manual works without video and shows a clear warning.
11. A stop on the rover's own dashboard also goes to Stopped. The rover reports it over the WebSocket.

**Recording drops:** every drop is saved with its start, its end, what was lost (video, commands or both) and what the controller did.

The model is loaded when the program starts, but it works on images only in Auto.

All times and the speed limit are starting values for testing.

**Reason labels:** `normal`, `stop_pressed`, `page_silent`, `image_too_old`, `rover_refused`, `rover_silent`, `repeated_drops`, `blocked`, `program_start`, `waiting_for_key`, `waiting_for_model`, `dashboard_stop`, `rover_timeout_long`, and `program_silent` from the rover link. In Stopped, the label stays the reason for that stop.

## Part 4: Web page

One HTML page with plain JavaScript, served by FastAPI. Only the laptop that runs the program can open it. It drives like a video game, with the keyboard.

**Keys**

| Keys | What happens |
|---|---|
| W or Up, held | Speed builds to the maximum in about 1.5 s |
| S or Down, held | Brakes first, then reverses |
| A / D or Left / Right, held | Turns more the longer it is held, full turn in about 0.5 s |
| Several keys together | Both apply, for example forward and right |
| A or D alone | Turns slowly on the spot |
| Keys released | Speed falls to zero in about 0.3 s, and steering returns to straight |
| Space | Stops at once |

The times are starting values for testing.

**On the screen**

- The live video fills the page.
- Only the keys being pressed appear, always as arrows: W and Up both show an up arrow.
- One bar shows the speed. Steering has no bar.
- The mode buttons, the STOP button and a status line: camera, rover, who drives, and why it stopped.
- There are no drive buttons to click.

**Behaviour**

- When the window loses focus, all keys count as released and the rover stops, also in Auto.
- STOP always works. Without a connection, the page sends it as soon as the connection is back.
- The page sends only speed, angle, mode and STOP to the controller. It never talks to the rover.
- Smooth steering follows `applySmoothSteer` from [carphysics2d](https://github.com/spacejack/carphysics2d) (MIT licence). Its copyright note stays with the copied code.

## Part 5: Model

In Auto, the rover drives around without hitting things.

**Input:** the newest image. **Output:** speed, angle and the image number.

**How it decides**

1. Depth Anything V2 Small (Apache 2.0 licence, already trained) turns the image into a picture of what is near and what is far.
2. A small rule of ours finds the side with the most open floor and turns it into an angle. Less open floor means a lower speed.

The model always gets the original JPEG. JPEG XL is only for storing images after a drive.

**Behaviour**

- It takes the newest image when it is free, and skips the ones in between.
- It must answer in under 200 ms, because of the 500 ms image limit in the controller.
- It works at 686x518, close to the size it was trained for. The 320x240 image is enlarged for it. This takes about 78 ms on a MacBook Air M5, so about 12 decisions a second. If the laptop gets hot and slow, a smaller size is one setting.
- Its files are stored on the laptop, because there is no internet on the rover's Wi-Fi.
- When every side is blocked, it stops, then turns slowly on the spot until it finds open floor. If it finds none in 5 seconds, the mode becomes Stopped.
- The depth model and the steering rule are separate, so each can be replaced alone.

**How it gets the distance in metres**

The model itself says only what is nearer and what is farther. The floor gives the metres. The camera is fixed to the rover, so each row of floor in the image is always at the same distance. We measure these distances once with a tape. For every image, the code then matches the model's result to the known floor and gets metres for everything else.

**From distance to smooth driving**

1. For each of 41 directions in view, from far left to far right, it works out how far the rover can drive before its body would touch something, with 10 cm to spare on each side.
2. It picks the best direction: long open floor, close to straight ahead, and close to the direction it is already steering.
3. The steering moves about a third of the way to that direction with each decision, 12 times a second. So the wheels turn gradually.
4. The speed follows the open distance without steps. It reaches the Auto speed at about 1.5 m and falls to zero at about 0.35 m.
5. It remembers the obstacles of the last 2 seconds, because the camera cannot see beside the rover. Without this, it turns into things that it has just passed.
6. When nothing is open for at least 0.5 m, it stops and turns slowly on the spot.

If the floor in front is hidden or does not fit the known distances, something is very close, and it counts as blocked. All values are starting values.

**Simulation on 18 December 2026:** 200 random rooms of 6x6 m with up to 9 obstacles, one minute in each, with 8% distance error, 250 ms delay and uneven motors.

| Steering | Rooms with a crash at 0.2 m/s | At 0.3 m/s |
|---|---|---|
| Smooth, 3 cm to spare, no memory | 23% | 33% |
| **Smooth, 10 cm to spare, 2 s memory (used)** | **2%** | **2%** |

In an earlier run of 60 rooms, steering with only left, centre and right jumped hard in 26% of its decisions. Smooth steering did so in less than 1%. The simulation tests the steering rule, not the depth model or the real rover.

**Why not a model that steers by itself:** models such as NoMaD go straight from image to movement. A [real-world test of five of them](https://arxiv.org/abs/2603.25937) found frequent collisions, even with the most advanced ones. `model.py` can be swapped later to try one on our recorded drives.

**Test on 18 December 2026**

Images from a robot driving on the floor (TUM RGB-D, `freiburg2_pioneer_360`), which come with true distances. They were made worse to imitate the ESP32 camera at 320x240. The floor was measured on 20 images, and the test used other images. 65 of them had a real obstacle, 1.3 to 3 m away.

| Size the model works at | Typical distance error on obstacles | Worst 10% of images, above | Time |
|---|---|---|---|
| 336x252 | 17% | 42% | 17 ms |
| 518x392 | 14% | 20% | 39 ms |
| **686x518 (used)** | **8%** | **14%** | **78 ms** |

- JPEG costs no accuracy that we could measure: the error over the whole image was 6.3% without JPEG and 6.5% with JPEG quality 75.
- In a dark, blurred image a pole was almost invisible to the model.
- Obstacles closer than 1.3 m, a camera as low as ours, and images from our own camera are not tested yet.
- A version of the model that answers in metres by itself was tested and is not used: its order of near and far was wrong too often.

## Part 6: Recorder

**Input:** every image from the video receiver, every command with the rover's reply, every answer of both models, and every drop.

**Output:** one folder per drive with the images and one SQLite database. The tables are in [DB_DESIGN.md](DB_DESIGN.md).

**Behaviour**

- It records from start to end, in every mode, also in Stopped. There is no record button.
- It saves every image and every row at once, with no batching. A test on the laptop showed that this is fast enough.
- It only writes. It never changes what the rover does.
- When less than 2 GB of disk is free, it stops saving images, keeps saving the rows, and the web page shows a warning. It never deletes old drives.
- Images come from the camera, and the math model's decisions come from the Dev Board. Each is saved when it arrives and neither waits for the other. The camera's image number links them when we read the data.
- If a write fails, driving continues and the web page shows a warning.

**Compressing after a drive**

When the program ends, `compress.py` turns the images of that drive into JPEG XL. Nothing is lost: the exact original JPEG can be restored. An original is deleted only after its compressed copy was restored and compared. If this is interrupted, the next start finishes it. It never runs while driving.

**Testing without the rover:** the fake camera and the fake rover feed it, and the test reads the database back.

## Shadow mode: the rover's math model

We add this to the rover's final code ourselves, together with the WebSocket.

The rover has its own small math model, which scores the left, centre and right of each image. It runs on the Dev Board in shadow: it decides on every image, and for now its decisions are on hold for comparison and do not move the motors. The laptop stores them next to its own model's decisions, so we can see where the two differ.

**What the laptop stores for each shadow decision:** arrival time, the camera's image number, decision (left, forward, right or blocked), the three scores and the confidence. Shadow decisions go only to the recorder, never to the controller.

**What the rover firmware must do**

- One loop in the camera takes each picture, numbers it and keeps the newest. If each viewer took its own pictures, the numbers would never match.
- The math model asks for the newest picture at a separate address, `/latest` on port 81, because the laptop uses the stream.
- `/latest` gives only a picture that was already sent to the laptop. So the laptop has the image behind each shadow decision, unless the Wi-Fi lost it.
- The laptop's images come straight from the camera and never wait for the math model.
- It sends each decision once over the WebSocket, with the image number, the three scores and the confidence. The rover link receives it and `main.py` passes it to the recorder, so no extra part is needed.
- Shadow mode never sets the motors, never refuses a laptop command and never resets the motor timeout. If it reset the timeout, the rover could keep driving after a laptop crash.

**Comparing:** the laptop model runs only in Auto, so the two are compared on Auto drives. In Manual, the shadow decisions can be compared with the person's driving.
