// Shows the server's version and memory at the bottom of the sidebar (#sidebar-footer): reads GET /api/status when the
// page loads, then again every memory_refresh_seconds while the tab is shown. A failed read shows no memory rather
// than an old one, and stays out of the error bar.

import { getStatus } from "./api.js";

// The seconds between two reads until one answers (the answer tells the interval).
const RETRY_SECONDS = 30;
const BYTES_PER_MB = 1024 * 1024;

// Returns the text of the footer: "v<version> · メモリ <n> MB", "v<version>" when the interval is 0, and "—" for the
// version not read yet and for the memory of a failed read (`memory` null with an interval other than 0).
export function statusText(version, memory, interval) {
  const shown = `v${version ?? "—"}`;
  if (interval === 0) return shown;
  return `${shown} · メモリ ${memory === null ? "—" : `${Math.round(memory / BYTES_PER_MB)} MB`}`;
}

// Starts reading the server's status into `footer`, once for the page.
export function watchServerStatus(footer) {
  // The version and the interval of the last read that answered (null before one did).
  let version = null;
  let interval = null;
  let timer = null;
  let reading = false;

  // Waits for the next read: none while the tab is hidden or with an interval of 0.
  function schedule() {
    const seconds = interval ?? RETRY_SECONDS;
    if (document.visibilityState === "hidden" || seconds === 0) return;
    timer = setTimeout(read, seconds * 1000);
  }

  async function read() {
    timer = null;
    reading = true;
    let memory = null;
    try {
      const status = await getStatus();
      ({ version, memory_refresh_seconds: interval } = status);
      memory = status.memory_bytes;
    } catch {
      // Shown as "メモリ —"; the next read may answer again.
    }
    reading = false;
    footer.textContent = statusText(version, memory, interval);
    schedule();
  }

  // Hidden, the tab reads nothing; shown again, it reads at once and counts the interval from there.
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    timer = null;
    if (document.visibilityState !== "hidden" && interval !== 0 && !reading) read();
  });
  read();
}
