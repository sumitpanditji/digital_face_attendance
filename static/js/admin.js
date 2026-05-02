async function loadStudents() {
  const res = await fetch("/students");
  const data = await res.json();
  const tb = document.getElementById("studentsBody");
  tb.innerHTML = "";
  for (const s of data.students || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${s.id}</td>
      <td>${escapeHtml(s.name)}</td>
      <td>${escapeHtml(s.roll || "")}</td>
      <td>${escapeHtml(s.class || "")}</td>
      <td class="table-actions"><button type="button" class="btn btn-sm btn-danger" data-del-student="${s.id}">Delete</button></td>
    `;
    tb.appendChild(tr);
  }
  tb.querySelectorAll("[data-del-student]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-del-student");
      if (!confirm(`Delete student #${id} and their photos & attendance?`)) return;
      const r = await fetch(`/students/${id}`, { method: "DELETE" });
      if (r.ok) {
        loadStudents();
        loadAttendance();
      } else alert("Delete failed");
    });
  });
}

async function loadAttendance() {
  const res = await fetch("/api/attendance_all");
  const data = await res.json();
  const tb = document.getElementById("attendanceBody");
  tb.innerHTML = "";
  for (const r of data.records || []) {
    const tr = document.createElement("tr");
    const typ = r.event_type === "out" ? "OUT" : "IN";
    const badge = r.event_type === "out" ? "danger" : "success";
    tr.innerHTML = `
      <td>${r.id}</td>
      <td>${r.student_id}</td>
      <td>${escapeHtml(r.name)}</td>
      <td>${escapeHtml(r.when)}</td>
      <td><span class="badge bg-${badge}">${typ}</span></td>
      <td class="table-actions"><button type="button" class="btn btn-sm btn-outline-danger" data-del-att="${r.id}">Delete</button></td>
    `;
    tb.appendChild(tr);
  }
  tb.querySelectorAll("[data-del-att]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-del-att");
      if (!confirm(`Delete attendance row #${id}?`)) return;
      const r = await fetch(`/attendance/${id}`, { method: "DELETE" });
      if (r.ok) loadAttendance();
      else alert("Delete failed");
    });
  });
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

document.getElementById("clearAllBtn").addEventListener("click", async () => {
  if (!confirm("Delete ALL attendance records? Students stay registered.")) return;
  const r = await fetch("/attendance_clear_all", { method: "POST" });
  if (r.ok) loadAttendance();
  else alert("Could not clear");
});

document.addEventListener("DOMContentLoaded", () => {
  loadStudents();
  loadAttendance();
});
