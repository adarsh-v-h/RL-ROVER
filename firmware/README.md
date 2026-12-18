# Rover firmware

Two programs, one for each board. Both open directly in the Arduino IDE.

| Folder | Board | Job |
|---|---|---|
| `main_board/` | ESP32 Dev Module with the TB6612FNG motor driver | Hosts the Wi-Fi, moves the motors, shows the dashboard, runs the math model in shadow |
| `camera/` | AI-Thinker ESP32-CAM with the OV3660 sensor | Takes and numbers the pictures and sends them |
| `original/` | | The code as received on 18 December 2026. Do not flash or change it |

**State on 18 December 2026:** both programs compile. They are **not tested on the boards**. The messages between the rover and the laptop are in [BUILD_PLAN.md](../docs/BUILD_PLAN.md).

## What to install

1. In the Arduino IDE, open Settings and add this "Additional boards manager URL": `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. In the Boards Manager, install **esp32 by Espressif Systems, version 3.3.13**. Do not take 4.x. This code was not compiled with it.
3. In the Library Manager, install these versions:

| Library | Author | Version |
|---|---|---|
| ArduinoJson | Benoit Blanchon | 7.4.3 |
| JPEGDEC | Larry Bank | 1.8.5 |
| WebSockets | Markus Sattler | 2.7.2 |

JPEGDEC also offers `bb_spi_lcd`. Choose "Install without dependencies", because the rover has no screen. The camera program needs none of these libraries.

## Board settings

| Setting in the Tools menu | Main board | Camera |
|---|---|---|
| Board | ESP32 Dev Module | AI Thinker ESP32-CAM |
| Partition Scheme | Default 4MB with spiffs (1.2MB APP/1.5MB SPIFFS) | No such setting; the board uses 3 MB |
| PSRAM | Disabled | No such setting; it is on |
| Upload Speed | 921600, or 115200 if the upload fails | No such setting; it is 115200 |
| Serial Monitor | 115200 baud | 115200 baud |

Leave every other setting as it is.

## Flashing order

Put the rover on a box first, so that the wheels turn freely.

1. **Main board.** Open `main_board/main_board.ino` and upload. It comes first because it hosts the Wi-Fi.
2. **Camera.** Open `camera/camera.ino` and upload. Without a USB base board, connect IO0 to GND, press reset, upload, remove the wire and press reset again.

## Check each board on its own

Join the Wi-Fi `ROVER_CONTROL` with the laptop or a phone. The password is in both `config.h` files.

**Main board**

1. The serial monitor shows `MAIN BOARD READY` and the addresses.
2. `http://192.168.4.1/` shows the dashboard. Without the camera, it says that there is no picture.
3. `http://192.168.4.1/api/status` shows `"left":0,"right":0`.
4. Open the dashboard in a browser on the laptop, open the browser's console (F12) and enter the lines below. The first answer is `{"type":"hello","timeout_ms":300}`.

   ```js
   w = new WebSocket("ws://192.168.4.1:81/"); w.onmessage = e => console.log(e.data)
   w.send('{"seq":1,"stop":false,"left":100,"right":100}')
   ```

   Enter the second line after the hello. The wheels turn for about 0.3 seconds. The answers are one `motors` message with `"by":"laptop"` and one with `"by":"timeout"`. Close the browser tab before the laptop program starts, because the rover talks to the newest connection only.

**Camera**, with the main board switched on

1. The serial monitor shows `Way used: JPEG from the sensor`. If it shows `RGB565`, the direct way did not start. The camera works, but it gives fewer pictures a second. Tell the laptop team.
2. It then shows `Connected as 192.168.4.50` and `CAMERA READY`.
3. `http://192.168.4.50/` shows live video. Close this page before the laptop program starts, because the stream has room for one reader.
4. `http://192.168.4.50:81/latest` shows one picture. In the browser's network view, `X-Image-Number` is higher after each reload.

## Test on the day

Keep the wheels off the ground for tests 1 to 3. Close the laptop program, because the rover refuses the dashboard's drive buttons while the laptop sends commands. If a result is wrong, change the constant, upload again and repeat the test.

| # | Do this | Right result | If it is wrong |
|---|---|---|---|
| 1 | Dashboard, manual page, hold the up arrow | Both wheels turn forward | Both backward: `MOTORS_REVERSED` in `main_board/config.h`. Only one backward: swap the two wires of that motor, or its `IN1` and `IN2` pins in the same file |
| 2 | Hold the left arrow | Left wheel backward, right wheel forward, so the rover turns left | Swap the three `PIN_LEFT_...` values with the three `PIN_RIGHT_...` values in `main_board/config.h` |
| 3 | Hold the up arrow, then switch off the Wi-Fi of the phone or laptop | The wheels stop in less than a second | Do not drive. Tell the laptop team |
| 4 | Hold a sheet of text in front of the camera and open its test page | The text is upright and readable | Upside down: `FLIP_VERTICAL`. Mirrored: `MIRROR`. Both are in `camera/config.h` |
| 5 | Put something with a busy pattern, such as a newspaper, on the floor at the rover's left. Open the autonomous page | The score LEFT is the lowest | `SWAP_IMAGE_SIDES` in `main_board/config.h` |
| 6 | Put the rover on the floor, repeat tests 1 and 2 at the lowest power | It drives forward and turns left | See tests 1 and 2 |
| 7 | Point the camera at a full newspaper page for 10 seconds, with the camera's serial monitor open | No `[CAMERA] No valid picture.` appears | Raise `SENSOR_JPEG_QUALITY` in `camera/config.h` from 12 to 16. A detailed picture can be too large for the camera's buffer, and a higher number makes it smaller |

Do test 1 before test 2, because `MOTORS_REVERSED` also changes the turns. Do test 5 after test 4. The received math model swaps left and right, and the received camera code did not turn the picture. We do not know yet if the swap is still right with the turned picture.

## What stops the motors

- No valid laptop command for 300 ms, or no dashboard command for 600 ms. This is checked every 10 ms in its own task, so a slow browser or a slow laptop cannot delay it.
- A STOP button on the dashboard. For the next 500 ms, the rover refuses driving commands from the laptop and from every dashboard. A button that is still held does not start the rover again. Press it again.
- A released drive button on the dashboard. This has no hold, so another direction works at once.
- The math model never moves or stops the motors.

All these times are in `main_board/config.h`.

A browser that takes the dashboard page very slowly can delay a stop that is pressed on another phone, because the dashboard serves one browser at a time. To stop a rover that the laptop drives, use STOP on the laptop first.

## Files

| Main board | Job |
|---|---|
| `config.h` | Everything a person may have to change |
| `motors` | The only part that moves the motors; timeouts and who may drive |
| `laptop_link` | The WebSocket |
| `math_model` | Scores and choice, as received |
| `shadow` | Gets images from the camera for the math model and reports its decisions |
| `dashboard`, `dashboard_page.h` | The web page and its addresses |
| `messages.h` | The records that the parts pass to each other |

| Camera | Job |
|---|---|
| `config.h` | Everything a person may have to change |
| `capture` | The sensor; JPEG directly, or the received way |
| `pictures` | The newest picture and the last one on the stream |
| `servers` | `/stream` on port 80 and `/latest` on port 81 |
| `wifi_link` | Connects, and connects again after a loss |

## Compile without the IDE

```sh
arduino-cli compile --warnings all -b esp32:esp32:esp32 main_board
arduino-cli compile --warnings all -b esp32:esp32:esp32cam camera
```
