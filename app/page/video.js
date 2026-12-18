import { openSocket, RETRY_MS } from "./socket.js";

export function showVideo(canvas) {
  const context = canvas.getContext("2d", { alpha: false });
  let newest = null;
  let drawing = false;

  async function draw(jpeg) {
    const image = await createImageBitmap(jpeg);
    if (canvas.width !== image.width || canvas.height !== image.height) {
      canvas.width = image.width;
      canvas.height = image.height;
    }
    context.drawImage(image, 0, 0);
    image.close();
  }

  async function drawNewest() {
    if (drawing) {
      return;
    }
    drawing = true;
    while (newest) {
      const jpeg = newest;
      newest = null;
      await draw(jpeg).catch(() => console.warn("A broken image was skipped."));
    }
    drawing = false;
  }

  function open() {
    const socket = openSocket("/video");
    socket.onmessage = ({ data }) => {
      newest = data;
      drawNewest();
    };
    socket.onclose = () => setTimeout(open, RETRY_MS);
  }

  open();
}
