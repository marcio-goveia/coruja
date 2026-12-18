// The page works without this script: it only highlights the visitor's system and copies the Pix code.
"use strict";

function visitorSystem() {
  const agent = navigator.userAgent;
  if (/Android|iPhone|iPad/.test(agent)) return null;
  if (/Windows/.test(agent)) return "windows";
  if (/Macintosh/.test(agent) && navigator.maxTouchPoints < 2) return "macos"; // iPads say Macintosh
  if (/Linux/.test(agent)) return "linux";
  return null;
}

const system = visitorSystem();
if (system) {
  document.querySelector(`[data-system="${system}"]`).classList.add("yours");
}
if (system === "windows") {
  // Only Windows has one obvious package; the others keep the link to the list.
  const button = document.getElementById("main-download");
  button.href = button.dataset.windows;
  button.textContent = button.dataset.windowsLabel;
}

const copyButton = document.getElementById("copy-pix");
const code = document.getElementById("pix-code");
copyButton.addEventListener("click", async () => {
  const status = document.getElementById("copy-status");
  try {
    await navigator.clipboard.writeText(code.value);
    status.textContent = copyButton.dataset.copied;
  } catch {
    code.hidden = false;
    code.focus();
    code.select(); // clipboard blocked: leave the code ready for a manual copy
    status.textContent = copyButton.dataset.failed;
  }
});
