// camera_add_student.js
// Training uses OpenCV face crops + RandomForest. Many near-identical frames add little;
// a smaller set of well-spaced frames = faster capture, smaller upload, similar accuracy.

const TARGET_SAMPLE_COUNT = 14; // ~12–15 range: enough variety without long capture
const FRAME_GAP_MS = 400; // time between shots so lighting/face angle differ a bit more
const JPEG_QUALITY = 0.92;

const startCaptureBtn = document.getElementById("startCaptureBtn");
const addStudentBtn = document.getElementById("addStudentBtn");
const video = document.getElementById("video");
const captureStatus = document.getElementById("captureStatus");
const progressBar = document.getElementById("progressBar");

let student_id = null;
let captured = 0;
let images = [];
let stream = null;

function setCaptureLabels() {
  startCaptureBtn.textContent = `Start capture (${TARGET_SAMPLE_COUNT} photos)`;
  if (captured === 0 && !stream) {
    captureStatus.textContent = `0 / ${TARGET_SAMPLE_COUNT} — move face slowly, good light helps`;
  }
}
setCaptureLabels();

document.getElementById("studentForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const res = await fetch("/add_student", { method: "POST", body: fd });
  if (!res.ok) {
    alert("Failed to save student info");
    return;
  }
  const j = await res.json();
  student_id = j.student_id;
  alert("Student info saved. Click Start capture, then keep your face in frame for a few seconds.");
  startCaptureBtn.disabled = false;
});

startCaptureBtn.addEventListener("click", async () => {
  startCaptureBtn.disabled = true;
  captured = 0;
  images = [];
  progressBar.style.width = "0%";
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
    video.srcObject = stream;
    await video.play();
    captureImagesLoop();
  } catch (err) {
    alert("Camera access error: " + err.message);
    startCaptureBtn.disabled = false;
  }
});

async function captureImagesLoop() {
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth || 640;
  canvas.height = video.videoHeight || 480;
  const ctx = canvas.getContext("2d");

  while (captured < TARGET_SAMPLE_COUNT) {
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", JPEG_QUALITY));
    images.push(blob);
    captured++;
    captureStatus.textContent = `Captured ${captured} / ${TARGET_SAMPLE_COUNT}`;
    progressBar.style.width = `${(captured / TARGET_SAMPLE_COUNT) * 100}%`;
    await new Promise((r) => setTimeout(r, FRAME_GAP_MS));
  }

  const form = new FormData();
  form.append("student_id", student_id);
  images.forEach((b, i) => form.append("images[]", b, `img_${i}.jpg`));
  const resp = await fetch("/upload_face", { method: "POST", body: form });
  if (resp.ok) {
    alert("Photos uploaded. Click Done to finish.");
    addStudentBtn.disabled = false;
  } else {
    alert("Upload failed");
    startCaptureBtn.disabled = false;
  }

  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
}

addStudentBtn.addEventListener("click", () => {
  alert("Student record complete. Returning to dashboard.");
  window.location.href = "/";
});
