# Learning-Based Autonomous Rover: Project Roadmap & Technical Progression

**Academic Context:** Mini Project BCS586 — Department of Computer Science & Engineering, JSSATE Bengaluru (VTU)  
**Target Completion:** December 2026  
**Core Methodology:** Progressive Autonomy (Deterministic Foundation → Pre-trained Image Model → Behavior Cloning → Reinforcement Learning)

> **Scope change (December 2026):** The ultrasonic sensors were removed from the rover, so Level 1 is on hold. An existing pre-trained image model makes the driving decisions on the laptop, so Level 3 (Behavior Cloning) and phase P6 are deferred. Sections below that mention distance sensing or Behavior Cloning describe the original plan.

---

## 1. Project Objectives & Core Engineering Challenges

The project aims to develop a physical robotic platform capable of sensing its immediate environment, assessing obstacle hazards in real time, and navigating safely using both deterministic algorithms and machine-learned policies.

![Project Objectives](images/project_objectives.png)

### Key Objectives

1. **Hardware & Control Stack:** Build and integrate a reliable 2WD dual-microcontroller rover platform with isolated power, distance sensing, orientation telemetry, and low-latency motor control.
2. **Perception Pipeline:** Develop a real-time computer vision observation pipeline combining near-field corridor analysis and multimodal sensor fusion.
3. **Synchronized Multimodal Data Collection:** Capture time-synchronized streams of camera frames, IMU readings, ultrasonic distances, wheel encoder ticks, and motor actuation commands during manual driving.
4. **Reproducible Dataset Construction:** Build structured datasets (SQLite metadata + filesystem video frames) partitioned into training, validation, and test splits for learning.
5. **Baseline & Behavior Cloning:** Establish an interpretable deterministic navigation baseline, followed by training an imitation learning (Behavior Cloning) neural network.
6. **Evaluation & Extensibility:** Quantitatively evaluate the rover's trajectory adherence, collision rate, and latency, preparing the architecture for PyBullet simulation and reinforcement learning extensions.

---

### Key Engineering Challenges

Autonomous physical robotics imposes real-world constraints that do not exist in purely simulated environments or offline machine learning tasks.

![Key Engineering Challenges](images/engineering_challenges.png)

1. **Multimodal Synchronization:** Camera frames (HTTP MJPEG) and sensor telemetry (WebSocket) arrive asynchronously at fluctuating rates. They must be accurately aligned to within a tight timestamp window ($\le 30\text{ ms}$) to prevent pairing actions with outdated frames.
2. **Real-Time Decision Latency:** The closed control loop—from camera sensor exposure and Wi-Fi transit to Python inference and motor response—must operate with low latency (<100 ms) to avoid reactive lag and catastrophic overshoot.
3. **Physical Safety & Error Recovery:** Physical collisions damage hardware. A supervisory deterministic safety layer must oversee all autonomous commands and execute emergency braking independently of the laptop.
4. **Policy Distribution Shift:** Behavior Cloning models suffer from error compounding when navigating unfamiliar states not present in human demonstration data. Addressing this requires robust baseline fallbacks and future DAgger or RL policies.

---

## 2. Five-Level Autonomy Progression Model

Autonomy is developed in progressive capability stages rather than built simultaneously. Each level builds upon a thoroughly validated lower tier.

```
+-----------------------------------------------------------------------------------+
| LEVEL 5: Multi-Model Target-to-Target Navigation (Goal Conditioning & Global Map) |
+-----------------------------------------+-----------------------------------------+
                                          ^
+-----------------------------------------+-----------------------------------------+
| LEVEL 4: Reinforcement Learning (PyBullet Simulation & Reward Optimization)       |
+-----------------------------------------+-----------------------------------------+
                                          ^
+-----------------------------------------+-----------------------------------------+
| LEVEL 3: Behavior Cloning (Imitation Learning from Human Demonstration Dataset)   |
+-----------------------------------------+-----------------------------------------+
                                          ^
+-----------------------------------------+-----------------------------------------+
| LEVEL 2: Perception + Logic Navigation (OpenCV Near-Field Mathematical Corridors) |
+-----------------------------------------+-----------------------------------------+
                                          ^
+-----------------------------------------+-----------------------------------------+
| LEVEL 1: Deterministic Sensor Logic (Ultrasonic Proximity Braking & Steering)     |
+-----------------------------------------+-----------------------------------------+
                                          ^
+-----------------------------------------+-----------------------------------------+
| FOUNDATION: Hardware Platform, Teleoperation, Multi-Plane Comms, SQLite Logging  |
+-----------------------------------------------------------------------------------+
```

---

### Foundation — Hardware & Teleoperation Platform

- **Objective:** Build a reliable, stable rover that can be driven manually via a web dashboard while logging clean, timestamped telemetry, actions, and video.
- **Criteria for Completion:**
  - Control loop round-trip latency <100 ms over Wi-Fi.
  - Link-loss watchdog cuts motor power within 300–500 ms of lost communication.
  - Telemetry and video frames logged to SQLite and disk without memory leaks or dropped frames.

---

### Level 1 — Basic Logic-Based Autonomous Control (On Hold)

- **Principle:** Explicit, hand-engineered rules operating purely on distance and IMU sensors without computer vision or machine learning.
- **Rule Architecture:**
  ```text
  IF front_ultrasonic < 20 cm:
      EMERGENCY_STOP()
  ELSE IF front_ultrasonic < 50 cm:
      IF right_ultrasonic_clear:
          STEER_RIGHT()
      ELSE:
          STEER_LEFT()
  ELSE:
      DRIVE_FORWARD(speed=NOMINAL)
  ```
- **Role in Stack:** Intended as the unbypassable low-level hardware safety reflex. Not active while the ultrasonic sensors are removed.

---

### Level 2 — Perception + Logic-Based Navigation

- **Principle:** Incorporates real-time camera imagery via classical mathematical computer vision to identify obstacles before they enter ultrasonic range.
- **Algorithm:**
  - Crops bottom 25% near-field region of the camera frame.
  - Evaluates Left, Center, and Right corridors using spatial gradients, line-pattern suppression, FFT vertical energy, and local variance.
  - Generates scalar obstacle scores $S_{L}, S_{C}, S_{R}$.
- **Decision Hierarchy:**
  ```text
  IF S_center < Threshold:
      ACTION = FORWARD
  ELSE IF S_left < Threshold:
      ACTION = TURN_LEFT
  ELSE IF S_right < Threshold:
      ACTION = TURN_RIGHT
  ELSE:
      ACTION = STOP_AND_REVERSE
  ```
- **Role in Stack:** Provides an interpretable, mathematically verifiable deterministic navigation baseline.

---

### Level 3 — Behavior Cloning: Learning to Imitate the Driver (Deferred)

- **Principle:** Trains a supervised convolutional neural network (CNN) or MLP to predict continuous steering and throttle commands directly from synchronized observation vectors $(F_t, T_t)$.
- **Workflow:**
  1. **Dataset Collection:** A human operator drives the rover through corridors and obstacles across diverse lighting conditions for 30–60 minutes.
  2. **Preprocessing:** Frames resized (e.g., 160x120), normalized, and paired with sensor data.
  3. **Model Training:** Supervised regression loss (Mean Squared Error) between predicted control actions $\hat{a}_t$ and logged expert human actions $a_t$:
     $$\mathcal{L}_{BC}(\theta) = \frac{1}{N}\sum_{i=1}^{N} \left\| \pi_\theta(s_i) - a_i \right\|^2$$
  4. **Validation:** Evaluating model trajectory error on hold-out driving sessions.
- **Limitation Addressed:** Distribution shift (covariate shift). Small prediction errors place the rover in unvisited states. The Level 1/2 safety layer catches these excursions before contact occurs.

---

### Level 4 — Reinforcement Learning: Learning Through Outcomes

- **Principle:** The rover learns optimal control policies by interacting with an environment, guided by an engineered scalar reward signal rather than fixed human examples.
- **Simulation-First Requirement:** Training an RL agent directly on physical hardware causes thousands of collisions. RL must first be implemented and stabilized in **PyBullet simulation**.
- **Markov Decision Process (MDP) Formulation:**
  - **State Space ($s_t$):** Camera feature embeddings, distance readings, linear velocity, angular yaw rate.
  - **Action Space ($a_t$):** Differential wheel PWM velocities $[v_L, v_R] \in [-1.0, 1.0]$.
  - **Reward Function ($r_t$):**
    $$r_t = w_{fwd} \cdot v_{progress} - w_{turn} \cdot |\omega| - w_{prox} \cdot \mathbf{1}_{dist < d_{safe}} - w_{coll} \cdot \mathbf{1}_{collision}$$
- **Sim-to-Real Transfer:** Domain randomization (perturbing friction, motor latency, lighting, and sensor noise in PyBullet) prior to zero-shot or fine-tuned deployment to the physical rover.

---

### Level 5 — Multi-Model Target-to-Target Autonomous System

- **Principle:** Full navigation between arbitrary target coordinates, decoupling high-level global path planning from low-level reactive obstacle avoidance.
- **Subsystem Architecture:**
  - **Global Planner (Topological / A* / Dijkstra):** Computes waypoints across a designated operating area using overhead ArUco positioning or visual odometry.
  - **Local Obstacle Avoidance Policy:** Executes real-time evasive maneuvers around unmapped dynamic obstacles while steering toward the active waypoint.
  - **Arbitration & Goal Conditioning:** Inputs current relative goal vectors $(r, \theta)$ to the policy network, allowing target-conditioned navigation.

---

## 3. Eight-Phase Execution Roadmap

The implementation timeline runs through **December 2026**, with explicit dependencies between hardware bring-up, data collection, and algorithm deployment:

```mermaid
flowchart TD
    P1["P1: Hardware Validation & Component Tests (2 weeks)"]
    P2["P2: Rover Physical Assembly & Integration (2-3 weeks)"]
    P3["P3: Backend, WebSocket & Dashboard Teleoperation (2 weeks)"]
    P4["P4: Manual Driving Sessions & Dataset Logging (3-4 weeks)"]
    P5["P5: OpenCV Perception & Corridor Baseline (2-3 weeks, parallel to P4)"]
    P6["P6: Behavior Cloning Policy Training & Evaluation (2 weeks)"]
    P7["P7: Full Autopilot Integration & Closed-Loop Testing (3-4 weeks)"]
    P8["P8: System Hardening, Latency Profiling & NFRs (Through Dec 2026)"]

    P1 --> P2 --> P3 --> P4
    P4 --> P6
    P5 --> P6
    P6 --> P7 --> P8
```

### Phase Breakdown & Acceptance Criteria

| Phase | Duration | Scope & Key Milestones | Acceptance Criteria |
|---|---|---|---|
| **P1** | 2 Weeks | Component bench-testing: verify TB6612FNG, ESP32, ESP32-CAM, MPU6050, HC-SR04. | Stable 5V logic rail under simulated motor stall; camera streaming over SoftAP. |
| **P2** | 2–3 Weeks | Chassis assembly, wiring harness, encoder disks, power isolation routing. | Rover moves forward/reverse/turns via PWM; encoders report wheel ticks accurately. |
| **P3** | 2 Weeks | Control Plane WebSocket, Data Plane MJPEG, FastAPI backend, web teleop UI. | Operator drives rover from web browser; control latency <100 ms; watchdog works. |
| **P4** | 3–4 Weeks | Extensive manual driving sessions; database logging of runs, actions, frames. | >5,000 synchronized $(s_t, a_t)$ records saved with valid timestamp alignment. |
| **P5** | 2–3 Weeks | OpenCV corridor extraction (bottom 25%), gradient/FFT scoring, rule ladder. | Near-field perception runs at >30 FPS on laptop; successfully detects obstacles. |
| **P6 (Deferred)** | 2 Weeks | Behavior Cloning network training in PyTorch; loss convergence; validation split. | Model achieves low validation MSE; steering predictions match human curves. |
| **P7** | 3–4 Weeks | Autopilot toggle integration; real-world autonomous runs with safety supervisor. | Rover navigates hallway without intervention; stops if path is fully obstructed. |
| **P8** | Ongoing | Latency profiling, PyBullet simulation prototyping, documentation, review defense. | Hard deadline: all functional work, testing, and reports complete by Dec 2026. |

---

## 4. Research Workstream Delegation

| Workstream | Lead | Core Focus & Verification Responsibilities |
|---|---|---|
| **Workstream 1: Hardware Validation & Sourcing** | **Adarsh V H** | Component bench-testing, voltage sag measurement under load, power supply isolation, physical chassis integrity, BOM procurement. |
| **Workstream 2: Backend & Real-Time Communications** | **Abhinav K** | Dual-plane networking, WebSocket latency benchmarking, Docker containerization, SQLite batch writing, teleoperation UI. |
| **Workstream 3: Perception & Mathematical CV Baseline** | **L V Raja Sekhara Reddy** | Near-field corridor segmentation (bottom 25%), spatial gradient & FFT energy scoring, ArUco overhead tracking, camera calibration. |
| **Workstream 4: Policy Learning & Simulation** | **Hemachand / Team** | Behavior Cloning dataset curation, PyTorch training pipeline, PyBullet simulation setup, reward engineering, DAgger research. |

---

## 5. Academic Literature Survey & Theoretical Foundation

A rigorous academic review requires understanding how existing literature informs the system design and identifying the exact technical contribution of this project.

### Literature Survey Matrix

| Prior Work | Core Method | Key Finding | Relevance to Project | Limitations / Addressed Gaps |
|---|---|---|---|---|
| **Pomerleau (1989)**<br>*ALVINN: Autonomous Land Vehicle in a Neural Network* | Supervised neural network mapping camera + laser rangefinder to steering. | Neural networks can directly learn steer angles from sensory inputs paired with human driving. | Validates our observation-to-action Behavior Cloning formulation. | Tested only in low-variability road lanes; no modern modular software architecture. |
| **Bojarski et al. (2016)**<br>*End to End Learning for Self-Driving Cars (NVIDIA)* | Deep CNN mapping raw camera pixels to steering commands from human driving data. | End-to-end learning eliminates the need for manual feature engineering. | Confirms camera-driven neural control feasibility on modest datasets. | Black-box model lacking interpretability; provides no explicit deterministic safety envelope. |
| **Ross, Gordon, Bagnell (2011)**<br>*DAgger: Dataset Aggregation* | Iterative imitation learning with on-policy expert correction during runs. | Standard Behavior Cloning suffers from quadratic error accumulation under covariate shift. | Informs our data collection strategy and highlights need for recovery demonstration data. | Requires continuous access to an expert driver during autonomous policy rollouts. |
| **Zhu et al. (2017)**<br>*Target-driven Visual Navigation using Deep RL* | Deep RL with target-conditioned visual inputs trained inside 3D simulation. | Visual navigation goals can be provided dynamically to policy networks. | Establishes the theoretical model for our Level 5 multi-model target navigation extension. | Enormous sample complexity (~millions of steps); requires high-fidelity simulation beforehand. |
| **This Project (Proposed Baseline)** | Localized near-field mathematical perception (bottom 25%) + supervised BC. | Fast, interpretable corridor hazard scoring combined with learned driving policies. | Establishes a transparent baseline and an unbypassable safety reflex layer. | Requires physical calibration of camera angle, lighting, and corridor boundaries. |

### Technical Synthesis & Review Defense Strategy

- **Project Positioning:** The project is neither an isolated hobby robot nor an abstract machine learning model running on offline datasets. It is an **integrated systems engineering platform** encompassing embedded firmware, low-latency networking, data engineering, computer vision, machine learning, and control theory.
- **Defensibility of Claims:**
  - We do *not* claim to have solved generalized autonomous driving or implemented full RL on physical hardware.
  - We *do* demonstrate a fully functional, low-cost physical rover with verified communication bounds (<100 ms), an interpretable deterministic computer vision baseline (~6 ms/frame), a timestamped multimodal data collection pipeline, and a clear path toward Behavior Cloning.

---

## 6. Official Project Artifacts & Review Inventory

The following master artifacts represent the verified documentation and presentation assets for the project:

- **Technical Architecture:** [SYSTEM_ARCHITECTURE_AND_SPEC.md](SYSTEM_ARCHITECTURE_AND_SPEC.md)
- **Roadmap & Progression:** [PROJECT_ROADMAP_AND_PROGRESSION.md](PROJECT_ROADMAP_AND_PROGRESSION.md)
- **Review Presentation Slides (Clean Final Master):** [Learning-Based-Autonomous-Rover-FINAL-5-SLIDES-CLEAN.pptx](Learning-Based-Autonomous-Rover-FINAL-5-SLIDES-CLEAN.pptx)
- **Official Presentation PDF:** [Learning-Based-Autonomous-Rover-Phase-1-Review.pdf](Learning-Based-Autonomous-Rover-Phase-1-Review.pdf)
- **Slide Speaking Script:** [Rover_Phase1_Slides_1_2_Presentation_Script.pdf](Rover_Phase1_Slides_1_2_Presentation_Script.pdf)
- **Institutional Synopsis Submission:** [RoverSynopsis.docx](RoverSynopsis.docx)
- **Hardware Demonstration Video:** [ESP32-Based-RC-CAR-Working Video.mp4](ESP32-Based-RC-CAR-Working%20Video.mp4)
- **Retained Visual Diagrams:** Located in [docs/images/](images/)
