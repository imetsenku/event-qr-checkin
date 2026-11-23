const resultEl = document.getElementById("scan-result");
let lastScan = "";
let lastScanAt = 0;

function showResult(payload) {
  const status = payload.status;
  if (status === "checked_in") {
    resultEl.className = "notice ok";
    resultEl.textContent = `Checked In — ${payload.attendee.full_name}`;
  } else if (status === "already_checked_in") {
    resultEl.className = "notice warn";
    resultEl.textContent = `Already checked in — ${payload.attendee.full_name}`;
  } else {
    resultEl.className = "notice warn";
    resultEl.textContent = payload.message || "Scan failed.";
  }
}

async function checkIn(ticketId) {
  const now = Date.now();
  if (ticketId === lastScan && now - lastScanAt < 2500) {
    return;
  }
  lastScan = ticketId;
  lastScanAt = now;

  try {
    const response = await fetch("/api/checkin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticket_id: ticketId }),
    });
    const payload = await response.json();
    showResult(payload);
  } catch (err) {
    showResult({ status: "invalid", message: "Could not reach the check-in server." });
  }
}

document.getElementById("manual-form").addEventListener("submit", function (event) {
  event.preventDefault();
  const ticketId = document.getElementById("ticket_id").value.trim();
  if (ticketId) {
    checkIn(ticketId);
  }
});

function startScanner() {
  if (!window.Html5Qrcode) {
    resultEl.textContent = "Scanner library did not load. Use the ticket ID field instead.";
    return;
  }
  const scanner = new Html5Qrcode("reader");
  Html5Qrcode.getCameras()
    .then((cameras) => {
      const cameraId = cameras.length ? cameras[cameras.length - 1].id : { facingMode: "environment" };
      return scanner.start(
        cameraId,
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => checkIn(decodedText.trim()),
        () => {}
      );
    })
    .catch(() => {
      resultEl.textContent = "Camera not available. Paste the ticket ID below.";
    });
}

startScanner();
