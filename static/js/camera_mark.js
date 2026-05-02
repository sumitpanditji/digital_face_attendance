const startMarkBtn = document.getElementById("startMarkBtn");
const stopMarkBtn = document.getElementById("stopMarkBtn");
const markVideo = document.getElementById("markVideo");
const markStatus = document.getElementById("markStatus");
const recognizedList = document.getElementById("recognizedList");

let markStream = null;
let markInterval = null;

startMarkBtn.addEventListener("click", async () => {
  startMarkBtn.disabled = true;
  stopMarkBtn.disabled = false;
  try {
    markStream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 } },
      audio: false,
    });
    markVideo.srcObject = markStream;
    await markVideo.play();
    markStatus.innerText = "Scanning…";
    markStatus.className = "mt-2 small text-primary";
    markInterval = setInterval(captureAndRecognize, 1200);
  } catch (err) {
    alert("Camera error: " + err.message);
    startMarkBtn.disabled = false;
    stopMarkBtn.disabled = true;
  }
});

stopMarkBtn.addEventListener("click", () => {
  if (markInterval) clearInterval(markInterval);
  markInterval = null;
  if (markStream) markStream.getTracks().forEach((t) => t.stop());
  markStream = null;
  markVideo.srcObject = null;
  startMarkBtn.disabled = false;
  stopMarkBtn.disabled = true;
  markStatus.innerText = "Stopped.";
  markStatus.className = "mt-2 small text-muted";
});

async function captureAndRecognize() {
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
      markStatus.innerText = `${evt} · ${j.name} (${conf}%)`;
      markStatus.className = "mt-2 small text-success fw-semibold";
      const li = document.createElement("li");
      li.className = "list-group-item";
      li.innerText = `${evt} · ${j.name} · ${new Date().toLocaleTimeString()}`;
      recognizedList.prepend(li);
    } else if (j.recognized && j.skipped) {
      markStatus.innerText = j.hint || "Too soon — same person within 2 minutes.";
      markStatus.className = "mt-2 small text-warning";
    } else {
      markStatus.innerText = j.hint || j.error || "Not recognized.";
      markStatus.className = "mt-2 small text-secondary";
    }
  } catch (err) {
    console.error(err);
  }
}
