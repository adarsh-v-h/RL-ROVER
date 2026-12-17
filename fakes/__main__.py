import argparse
import signal
import threading
from pathlib import Path

from fakes.camera import FakeCamera
from fakes.rover import FakeRover


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m fakes")
    parser.add_argument("--images", type=Path, required=True, help="folder with JPEG files")
    args = parser.parse_args()
    files = sorted(p for p in args.images.iterdir() if p.suffix.lower() in {".jpg", ".jpeg"})
    if not files:
        parser.error(f"no JPEG files in {args.images}")
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    images = [p.read_bytes() for p in files]
    with FakeCamera(images, stream_port=8080, latest_port=8081) as camera:
        with FakeRover(http_port=8082, ws_port=8083) as rover:
            print(f"camera stream  {camera.stream_url}", flush=True)
            print(f"camera latest  {camera.latest_url}", flush=True)
            print(f"rover http     {rover.http_url}", flush=True)
            print(f"rover ws       {rover.ws_url}", flush=True)
            stop.wait()


if __name__ == "__main__":
    main()
