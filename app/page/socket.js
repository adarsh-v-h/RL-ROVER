export const RETRY_MS = 500;

export const openSocket = (path) => new WebSocket(`ws://${location.host}${path}`);
