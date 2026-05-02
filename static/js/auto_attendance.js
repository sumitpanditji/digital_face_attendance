const markVideo = document.getElementById("markVideo");
const markStatus = document.getElementById("markStatus");
const recognizedList = document.getElementById("recognizedList");
const toggleCamBtn = document.getElementById("toggleCamBtn");

let markStream = null;
let markInterval = null;
let paused = false;
const SCAN_MS = 1400;

async function startCamera() {
  markStream = await navigator.mediaDevices.getUserMedia({
    video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
    audio: false,
  });
  markVideo.srcObject = markStream;
  await markVideo.play();
  markStatus.textContent = "Camera on — scanning for faces…";
  markStatus.className = "status-line mt-2 text-success";
}

function stopCamera() {
  if (markInterval) {
    clearInterval(markInterval);
    markInterval = null;
  }
  if (markStream) {
    markStream.getTracks().forEach((t) => t.stop());
    markStream = null;
  }
  markVideo.srcObject = null;
}

function startScanLoop() {
  if (markInterval) clearInterval(markInterval);
  markInterval = setInterval(captureAndRecognize, SCAN_MS);
}

async function captureAndRecognize() {
  if (paused || document.visibilityState !== "visible") return;
  if (!markStream || !markVideo.videoWidth) return;

  const canvas = document.createElement("canvas");
  canvas.width = markVideo.videoWidth || 640;
  canvas.height = markVideo.videoHeight || 480;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(markVideo, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.85));
  const fd = new FormData();
  fd.append("image", blob, "snap.jpg");
  try {
    const res = await fetch("/recognize_face", { method: "POST", body: fd });
    const j = await res.json();

    if (j.recognized && !j.skipped) {
      const evt = (j.event_type || "in").toUpperCase();
      const conf = Math.round((j.confidence || 0) * 100);
      markStatus.textContent = `${evt}: ${j.name} (${conf}% confident)`;
      markStatus.className = "status-line mt-2 text-success";
      const li = document.createElement("li");
      li.className = "list-group-item list-group-item-dark";
      li.textContent = `${evt} · ${j.name} · ${new Date().toLocaleTimeString()}`;
      recognizedList.prepend(li);
      while (recognizedList.children.length > 40) recognizedList.removeChild(recognizedList.lastChild);
    } else if (j.recognized && j.skipped) {
      markStatus.textContent = j.hint || "Too soon — wait before next scan.";
      markStatus.className = "status-line mt-2 text-warning";
    } else {
      markStatus.textContent = j.hint || j.error || "Looking for a face…";
      markStatus.className = "status-line mt-2 text-secondary";
    }
  } catch (e) {
    console.error(e);
    markStatus.textContent = "Network error — retrying…";
  }
}

toggleCamBtn.addEventListener("click", () => {
  paused = !paused;
  toggleCamBtn.textContent = paused ? "Resume camera" : "Pause camera";
  markStatus.textContent = paused ? "Paused — click resume to continue." : "Camera on — scanning…";
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
});

(async () => {
  try {
    await startCamera();
    startScanLoop();
  } catch (err) {
    markStatus.textContent = "Camera error: " + err.message;
    markStatus.className = "status-line mt-2 text-danger";
  }
})();

window.addEventListener("beforeunload", () => stopCamera());
