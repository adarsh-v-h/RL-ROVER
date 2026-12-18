# Self-Driving Rover

A rover that drives itself from its camera feed, using an existing pre-trained
image model on the laptop, with OpenCV-based perception, a live web dashboard, and an
autopilot toggle for switching between manual and policy-driven control.

Full architecture, hardware BOM, and phased plan: see [System Architecture & Spec](docs/SYSTEM_ARCHITECTURE_AND_SPEC.md) and [Project Roadmap & Progression](docs/PROJECT_ROADMAP_AND_PROGRESSION.md).

## Repo Structure

```
firmware/     Code for the ESP32 main board and the ESP32-CAM (Arduino)
app/          The laptop program: video in, driving model, recorder, web page
fakes/        Fake camera and fake rover, to try the program without the rover
tests/        Tests for the laptop program
brain/        OpenCV perception, compression, and the driving model (Python)
backend/      Command arbiter + WebSocket server (Python)
frontend/     Live dashboard, manual controls, autopilot toggle
docs/         Project plan, architecture diagrams, data/message schema
```

The `brain/`, `backend/` and `frontend/` folders are kept for a later move back to that template.

## Prerequisites

- **For firmware work:** the Arduino IDE.
- **For the laptop program (`app/`):** Python 3.13 and [uv](https://docs.astral.sh/uv/).
- **Git**, obviously, and ideally add yourself to the repo as a collaborator
  before cloning.

## Getting Started (Firmware)

Everything about the two boards, from the libraries to flashing and the first checks, is in [firmware/README.md](firmware/README.md).

## Getting Started (Brain / Backend) — once those folders exist

We are creating 2 separate containers, one is the backend of the Web Application and the other is the brain. <br>
To bring up the container of backend:
```bash
cd backend
docker build -t rover-backend .      
docker run --rm rover-backend
```
To bring up the container of the brain
```bash
cd brain    
docker build -t rover-brain . 
docker run --rm rover-brain
```
## Getting Started (Frontend) — 

```bash
cd frontend
npm install
npm run dev
```

## Run it

```bash
uv sync
uv run python -m app.model_files   # once, needs internet
```

Join the rover's Wi-Fi, then start the program. It opens the page in the browser.

```bash
uv run python -m app.main
```

Keys on the page: `W` or `Up` forward, `S` or `Down` back, `A` or `Left` and `D` or `Right` steer, `Space` STOP. The buttons choose Manual or Auto. Ctrl+C in the terminal ends the drive and compresses its images.

To try it without the rover, start the fakes with a folder of JPEG images:

```bash
uv run python -m fakes --images <folder>
```

Then write a `rover.toml` in the repo root with the addresses that this command prints, and start the program in a second terminal:

```toml
camera_stream_url = "http://127.0.0.1:8080/stream"
rover_http_url = "http://127.0.0.1:8082"
rover_ws_url = "ws://127.0.0.1:8083/"
```

`rover.example.toml` lists the other settings that are changed on the day.

After a drive in Auto, compare our model with the rover's math model. This writes `comparison.md` into the newest drive's folder in `recordings/`:

```bash
uv run python -m app.compare
```

To run the tests:

```bash
uv run pytest
```

## Contributing
See CONTRIBUTING.md

## Team

Adarsh V H, Abhinav K, Lakkasani Venkata Rajasekhara Reddy, Hemachand

## License

Copyright (c) 2026 Adarsh V. H. and Contributors.

This project is source-available for review and collaboration purposes.

Viewing, cloning for local inspection, submitting issues, and contributing via pull requests are permitted.

Reuse of any part of this code in another project is prohibited without prior written permission.

See `LICENSE.md` for full details.