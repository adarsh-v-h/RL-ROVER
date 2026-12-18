const CAUSES = {
  page_silent: "this page was silent.",
  rover_silent: "the rover does not answer.",
  image_too_old: "the video or the model is too slow.",
  repeated_drops: "the connection dropped too often.",
  rover_refused: "the rover refused a command.",
  dashboard_stop: "somebody pressed stop on the rover's page.",
  rover_timeout_long: "the rover's own stop time is too long.",
  blocked: "no free way was found.",
  program_silent: "the program was too slow.",
};

const STATUS = {
  manual: {
    normal: "Manual: you drive.",
    waiting_for_key: "Manual: press a drive key.",
  },
  auto: {
    normal: "Auto: the model drives.",
    waiting_for_model: "Auto: waiting for the model.",
  },
  stopped: {
    program_start: "Stopped. Choose a mode.",
    stop_pressed: "Stopped by you.",
  },
};

export const REFUSALS = {
  rover_timeout_unknown: "Auto is not possible: the rover did not say its stop time.",
  rover_timeout_long: "Auto is not possible: the rover's own stop time is too long.",
  no_video: "Auto is not possible: there is no video.",
};

export const WARNINGS = {
  disk_full: "The disk is nearly full. Images are not saved.",
  write_failed: "Recording failed. Some data is not saved.",
};

export const NO_CONNECTION = "No connection to the program.";
export const TAKEN_OVER = "This page was opened somewhere else. Reload to drive here.";

export function statusText(mode, reason) {
  const start = mode === "stopped" ? "Stopped" : "Waiting";
  return STATUS[mode][reason] ?? `${start}: ${CAUSES[reason]}`;
}
