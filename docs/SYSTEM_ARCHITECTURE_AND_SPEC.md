# Learning-Based Autonomous Rover: System Architecture & Technical Specification

**Project Title:** Learning-Based Autonomous Rover  
**Target Platform:** Dual-MCU 2WD Robotic Vehicle + Edge/Laptop Compute  
**Target Completion:** December 2026  

---

## 1. System Overview & Core Principles

The Learning-Based Autonomous Rover is a low-cost, cyber-physical robotics platform designed to study closed-loop autonomous navigation. Rather than relying on purely hardcoded reactive behaviors or opaque black-box end-to-end models without safety guarantees, this system implements a **dual-track autonomy architecture**:

1. **Deterministic Near-Field Perception Baseline:** A localized mathematical computer vision pipeline analyzing the camera frame in real time to provide interpretable corridor safety assessments.
2. **Pre-trained Image Model:** An existing model that takes camera frames and returns a driving action. Behavior Cloning on our own driving data is deferred.
3. **Deterministic Safety Layer:** A hardware-enforced supervisory boundary (link-loss watchdog, manual override arbitration) that prevents unconstrained neural network actions from reaching physical actuators.

```
+-----------------------------------------------------------------------------------+
|                                  THE AUTONOMY LOOP                                |
|  [ Sense ] ---> [ Perceive ] ---> [ Observe ] ---> [ Decide ] ---> [ Control ]    |
|      ^                                                                   |        |
|      |                                                                   v        |
|      +----------------------- [ Act & Feedback ] <-----------------------+        |
+-----------------------------------------------------------------------------------+
```

![Autonomy Feedback Loop](images/autonomy_feedback_loop.png)

### High-Level Three-Tier Pipeline

The system is partitioned into three distinct operational layers: physical edge hardware, edge/laptop compute station, and physical actuation.

![System Pipeline Overview](images/system_pipeline_overview.png)

1. **Physical Rover (Edge Sensing & Embedded Control):** ESP32 Dev Board and ESP32-CAM executing local motor control, telemetry acquisition, camera streaming, and real-time safety reflexes.
2. **Laptop / Base Station (Compute Plane):** Hosts the backend server and autopilot stack (via containerized services), running OpenCV perception, timestamp synchronization, logging, state observation building, and policy inference.
3. **Rover Actuation (Closed-Loop Movement):** High-speed return of motor commands via the low-latency network link, executing differential steering in the physical environment.

---

## 2. Hardware Platform & Electrical Specification

### Physical Rover Prototype

![Rover Hardware Prototype](images/rover_hardware_prototype.png)

The physical platform is a compact two-wheel differential drive chassis (2WD) engineered with dedicated compute, vision, and power distribution subsystems.

### Dual-Microcontroller Architecture

To prevent compute starvation and avoid pin contention, the onboard processing is split across two dedicated microcontrollers:

```
                       +-----------------------------------+
                       |         ESP32-CAM (OV3660)        |
                       | - Hosts SoftAP (max_connections=2)|
                       | - HTTP / MJPEG Data Plane Stream  |
                       +-----------------+-----------------+
                                         |
                                (Local Wi-Fi Link)
                                         |
                       +-----------------v-----------------+
                       |          ESP32 DEV BOARD          |
                       | - Wi-Fi Station Mode              |
                       | - WebSocket Control Plane Link    |
                       | - PWM Motor Control (LEDC)        |
                       | - Sensor Ingestion (I2C / GPIO)   |
                       | - Local Link-Loss Watchdog        |
                       +--------+-----------------+--------+
                                |                 |
                       +--------v-------+ +-------v--------+
                       | TB6612FNG      | | Sensors Suite  |
                       | & 2x BO Motors | | IMU,           |
                       |                | | Wheel Encoders |
                       +----------------+ +----------------+
```

1. **ESP32-CAM (Vision & SoftAP Host):**
   - **Role:** Dedicated video streamer and local network coordinator.
   - **Camera:** OV3660 3MP image sensor (configured at QVGA 320x240 / QQVGA 160x120 for minimal streaming latency).
   - **Networking:** Operates as a Wi-Fi SoftAP (`max_connection = 2`, WPA2-PSK secured) accommodating only the primary ESP32 and the laptop.
   - **Sensor Output:** The OV3660 encodes JPEG on the sensor itself, so the ESP32 only forwards finished frames. Streaming stays at QVGA or below; the extra native resolution is not used, because frames are downscaled before perception and larger frames would only add readout time and Wi-Fi load.
   - **Programming Interface:** ESP32-CAM-MB micro-USB programming shield (CH340G auto-download circuit).

2. **ESP32 Dev Board 30-Pin (Control, Sensors & Reflexes):**
   - **Role:** Actuator control, sensor acquisition, and real-time safety.
   - **Networking:** Joins the ESP32-CAM SoftAP in Wi-Fi station mode.
   - **Actuation:** Generates dual PWM channels via native ESP32 `LEDC` hardware timers to control motor speed and directional H-bridge pins on the TB6612FNG driver. The driver's `STBY` pin must be held HIGH for the motors to run.
   - **Local Reflexes:** Runs the link-loss watchdog independent of laptop connectivity.

### Confirmed Bill of Materials (BOM)

| Component | Function / Role | Indian Source & SKU | Est. Price (INR) | Hardware Status |
|---|---|---|---|---|
| **ESP32 Dev Board (30-pin)** | Sensors, motors, watchdog & safety reflexes | Robocraze (SKU TIFCC0162) | ₹385 | Confirmed, Acquired & Tested |
| **ESP32-CAM (OV3660 3MP)** | Dedicated video capture and SoftAP host | To be confirmed | ~₹400 (to be confirmed) | Confirmed |
| **ESP32-CAM-MB Shield** | Micro-USB programmer with auto-reset circuit | Probots.co.in (SKU PRO5609) | ₹149 | Confirmed, Acquired & Tested |
| **2WD Smart Robot Car Chassis** | Acrylic chassis, 2x BO gear motors, castor, 2x speed encoders | Robocraze (SKU TIFMC0105) | ₹286 | Confirmed, Acquired |
| **TB6612FNG Dual Motor Driver** | 1.2A-per-channel H-bridge driver for differential drive motors (replaces the L298N) | To be confirmed | To be confirmed | Acquired |
| **MPU6050 6-DOF IMU** | 3-axis accelerometer + 3-axis gyroscope (tilt/stalling) | Robocraze (SKU TIFSS0063) | ₹141 | Confirmed, Acquired |
| **HC-SR04 Ultrasonic Sensors (x2)** | Near-field obstacle detection (1 forward, 1 angled ~18°) | Robocraze (SKU TIFSS0171) | ₹144 (₹72 ea) | Acquired, Removed from Rover |
| **MP1584EN Fixed 5V Buck Converter**| Clean, isolated logic power regulation | Indian Robo Store | ₹55 | Confirmed |
| **Full-size Breadboard (830 pts)** | Prototyping and interconnects (wide format) | Robu.in | ₹60 | Confirmed, Acquired |
| **Jumper Wire Assortment (120 pcs)**| 40x M-M, 40x F-F, 40x M-F 20cm ribbons | Robocraze (SKU TIFCB1370) | ₹123 | Confirmed, Acquired |
| **Misc (M3 screws, tape, AA cells)**| Mechanical assembly and chassis vibration isolation | Local Hardware / Retail | ~₹200 | Acquired |
| **Total Confirmed BOM** | | | **~₹1,943 + motor driver** | |

*Hardware Headroom Note:* The budget remains well under ₹3,000–5,000, leaving contingency for damaged sensor modules or dual-battery upgrades.

### Electrical & Power Isolation Architecture

```
     +--------------------------------------------------------------+
     |                    4x AA Battery Pack (~6V)                  |
     +---------------+------------------------------+---------------+
                     |                              |
         [ Unregulated Battery Rail ]   [ Input Voltage: ~6V saggy ]
                     |                              |
                     v                              v
             +---------------+             +-----------------+
             |  TB6612FNG    |             | MP1584EN Buck   |
             |  Power Input  |             | Converter       |
             +-------+-------+             +--------+--------+
                     |                              |
             [ Motor Current ]              [ Regulated 5V ]
                     v                              v
             +---------------+             +-----------------+
             | 2x BO Motors  |             | ESP32 Dev Board |
             | (Inductive)   |             | & ESP32-CAM     |
             +---------------+             +-----------------+
                     |                              |
                     +--------------+---------------+
                                    |
                            [ COMMON GROUND ]
```

1. **Power Isolation & Brownout Prevention:**
   - Motor stall currents cause severe voltage dips on unregulated battery leads.
   - Powering the ESP32 microcontrollers from shared unregulated leads causes MCU brownout resets mid-drive. The TB6612FNG has no onboard 5V regulator, so it cannot power them either.
   - A dedicated **MP1584EN step-down buck converter** steps the battery voltage down to a steady, fixed 5.0V output dedicated exclusively to the ESP32 Dev Board and ESP32-CAM `5V` pins.
2. **Common Ground Reference:**
   - The negative battery rail, MP1584EN output ground, TB6612FNG ground, and ESP32 grounds are tied together to ensure PWM signals reference a common 0V baseline.

---

## 3. Communication & Networking Architecture

### Two-Plane Network Separation

A unified link carrying streaming video and motor commands experiences packet serialization delays: an oversized JPEG frame blocks high-priority control packets. The rover architecture establishes two completely distinct network channels:

```
  ROVER HARDWARE                                           LAPTOP / HOST
+------------------+                                   +-------------------+
| ESP32 Dev Board  |<====== Control Plane (WebSocket) =======>| FastAPI Backend   |
| (Station Client) |        - Telemetry Ingestion      |       | (Bridge Network)  |
|                  |        - Motor Command Packets    |       +---------+---------+
+------------------+        - Link Heartbeats (<100ms) |                 |
                                                                         v
+------------------+                                           +-------------------+
| ESP32-CAM        |------- Data Plane (HTTP MJPEG) ---------->| Autopilot / Brain |
| (SoftAP Host)    |        - Video Frames Stream              | (Bridge Network)  |
+------------------+        - Independent of Control           +-------------------+
```

1. **Control Plane (Persistent WebSocket):**
   - Transports lightweight, compact JSON or binary payloads: telemetry packets from the rover and motor control directives from the backend.
   - Operating Latency Target: typical round-trip latency **<100 ms**; preferred normal operation **<50 ms**.
   - No video or heavy binary data is allowed over this socket.
2. **Data Plane (HTTP MJPEG Stream):**
   - ESP32-CAM streams continuous JPEG frames via HTTP multipart boundary chunks directly to the backend/browser.
   - If Wi-Fi bandwidth degrades, video frames drop without delaying the WebSocket control channel.

### Drive Command Format (Laptop to Rover)

The backend sends one JSON message per command over the Control Plane WebSocket:

```json
{"seq": 880, "stop": false, "left": 30, "right": 10}
```

| Field | Range | Meaning |
|---|---|---|
| `seq` | Increases by 1 | Matches a command to the logs and to delay measurements |
| `stop` | `true` / `false` | When `true`, stop the motors and ignore `left` and `right` |
| `left`, `right` | -100 to 100 | Power for each wheel in percent; negative runs the wheel backwards |

- The backend turns speed and angle into `left` and `right`, so turning is tuned on the laptop without reflashing the rover.
- Each command replaces the previous one. Commands are never queued.
- The Dev Board treats a broken message or a missing field as `stop`.

### Local Safety Reflexes & Link-Loss Watchdog

Physical safety is prioritized over networked intelligence. The ESP32 Dev Board executes autonomous deterministic safety routines locally:

```
[ Control Heartbeat ]  ---> Missing > 300-500ms ---> Watchdog Triggers ---> Cut Motors
```

1. **Close-Range Obstacle Reflex (Removed):**
   - The HC-SR04 sensors were taken off the rover because the hardware team saw higher latency on the ESP32 with them connected.
   - The rover has no local obstacle stop. If the model misses an obstacle, only a person on manual override can stop the rover, so autonomous runs need low speed and an operator.
2. **Link-Loss Watchdog:**
   - The rover expects heartbeat packets at least every 100 ms.
   - If no packet arrives within **300–500 ms** (e.g., laptop crash, Wi-Fi disconnect, process hang), the motor driver pins are cut immediately (`STOP`), preventing the rover from running away on stale commands.
   - Reconnection attempts occur automatically using exponential backoff.

### Deferred Escalation: ESP-NOW Base Station

If Wi-Fi interference in crowded environments prevents achieving the <50 ms Control Plane target, the architecture allows adding a third ESP32 Dev Board as a stationary USB-serial base station on the laptop, communicating with the rover via the 2.4GHz connectionless **ESP-NOW** protocol (~1–5 ms radio latency), while video remains on standard Wi-Fi.

---

## 4. Perception Pipeline & Deterministic Baseline

To build a reliable foundation before training complex learning policies, the rover implements a **deterministic near-field mathematical perception baseline**.

### Near-Field Corridor Analysis (Bottom 25% Frame)

Standard whole-image models suffer from background distraction (walls, ceilings, background illumination). For ground obstacle avoidance, only the path immediately in front of the wheels matters.

```
+--------------------------------------------------------------+
|                                                              |
|                  IGNORED BACKGROUND REGION                   |
|                  (Ceilings, distant walls)                   |
|                                                              |
+==============================================================+  <-- Frame Split (75% mark)
|          | ACTIVE NEAR-FIELD PERCEPTION ZONE (Lower 25%)     |
|          |                                                   |
|  LEFT    |                 CENTER                  |  RIGHT  |
| CORRIDOR |                CORRIDOR                 |CORRIDOR |
| (Score)  |                 (Score)                 | (Score) |
+----------+-----------------------------------------+---------+
```

1. **Region of Interest (ROI):** The incoming frame is cropped to the bottom 25% height slice.
2. **Three-Corridor Partition:** The slice is partitioned into **Left**, **Center**, and **Right** vertical corridors.
3. **Four Mathematical Feature Metrics:** Each corridor is evaluated using lightweight classical CV operations:
   - **Spatial Gradients:** Sobel filter intensity detecting edge density and obstacle boundaries.
   - **Line-Pattern Suppression:** Rejection of horizontal floor tile seams and surface lines to avoid false obstacles.
   - **FFT Vertical Energy:** High-frequency spatial Fourier transform energy indicating physical 3D obstacles breaking ground continuity.
   - **Local Variance:** Texture roughness distinguishing flat floor from raised objects.
4. **Corridor Score & Threshold Evaluation:**
   - The four features are normalized and summed into a scalar obstacle score per corridor: $S_{left}, S_{center}, S_{right}$.
   - Decisions follow a prioritized rule ladder against a calibrated threshold $\tau$:

```python
if S_center < TAU:
    action = "GO_STRAIGHT"
elif S_left < TAU:
    action = "STEER_LEFT"
elif S_right < TAU:
    action = "STEER_RIGHT"
else:
    action = "STOP_AND_REVERSE"
```

*Benchmark Performance:* Runs in ~6.0–6.8 ms per frame with ~0.53 W power draw, providing a robust deterministic baseline against which machine learning policies can be compared.

### Latency Management & Frame Queuing

- **Autopilot Frame-Buffer Cap = 1:** The image processing queue is strictly capped at 1 frame. If inference takes longer than frame capture, queued frames are dropped immediately so the policy always computes actions against the freshest observation.

---

## 5. Data Engineering & Teleoperation Pipeline

![Data Engineering Pipeline](images/data_engineering_pipeline.png)

### Multimodal Data Synchronization

Behavior Cloning (deferred) requires clean $(s_t, a_t)$ observation-action pairs. Because video arrives via HTTP and sensor telemetry arrives via WebSockets, timestamps are critical:

- Every camera frame $F_t$ and telemetry packet $T_t$ receives an arrival timestamp in microseconds.
- A **temporal pairing window** (e.g., $\Delta t \le 30\text{ ms}$) associates motor actions $A_t$ to the nearest synchronized sensor state and camera frame.
- Unaligned or jitter-corrupted samples are discarded before saving.

### Closed-Loop Autonomy Dataflow

![Closed-Loop Dataflow](images/architecture_dataflow_closed_loop.png)

### SQLite & Storage Architecture

Data storage is decoupled between relational metadata and large binary assets:

1. **Disk Filesystem:** Raw video files are written directly to disk under `sessions/run_<id>/video.mp4` or individual JPEG frames.
2. **SQLite Database Schema:** Contains lightweight structured records with indexing:
   - `runs`: Session metadata (`run_id`, timestamp, operator, environmental notes, total frames).
   - `telemetry`: Timestamped readings (`run_id`, `ts`, `ultrasonic_cm` (null while the sensors are removed), `imu_ax`, `imu_ay`, `imu_az`, `wheel_speed_l`, `wheel_speed_r`).
   - `actions`: Commanded actions (`run_id`, `ts`, `stop`, `left`, `right`, `source: manual|autopilot`).
   - `frames`: Image metadata (`run_id`, `frame_index`, `ts`, `file_path`, `paired_action_id`).
3. **Single-Worker Batch Flushing:**
   - Writing to SQLite on every packet causes disk I/O contention and control lag.
   - Records are appended to an in-memory queue and flushed in batches (~100 records) using a dedicated background executor thread, ensuring atomic writes without blocking the async FastAPI control loop.

---

## 6. Command Arbitration & Control Modes

The control flow supports instantaneous switching between manual driving and autonomous policies:

```
+--------------------+        +---------------------+
| Human Teleop       |        | Autopilot Policy    |
| (Frontend UI)      |        | (Pre-trained Model) |
+---------+----------+        +----------+----------+
          |                              |
          +--------------+---------------+
                         |
                         v
             +-----------------------+
             | Command Arbiter       | <--- Autopilot Toggle State
             +-----------+-----------+
                         |
                         v
             +-----------------------+
             | Deterministic Safety  | <--- Local Link-Loss Watchdog
             +-----------+-----------+
                         |
                         v
             +-----------------------+
             | ESP32 Motor Actuation |
             +-----------------------+
```

1. **Autopilot Toggle:** A UI switch on the web dashboard dictates whether the arbiter routes human teleoperation commands or policy-generated outputs.
2. **Continuous Background Inference:** Even when manual mode is active, the Autopilot policy continuously computes decisions. Toggling autonomy produces instant engagement without model warm-up delays.
3. **Manual Override Priority:** Any manual input on the teleoperation joystick or pressing `Spacebar` immediately revokes autonomy and asserts human control.
