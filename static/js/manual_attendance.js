document.addEventListener("DOMContentLoaded", async () => {
  const sel = document.getElementById("studentSelect");
  if (!sel) return;

  sel.innerHTML = '<option value="">— Select student —</option>';

  try {
    const res = await fetch("/students");
    const data = await res.json();
    const list = data.students || [];
    list.sort((a, b) => a.id - b.id);
    for (const s of list) {
      const o = document.createElement("option");
      o.value = String(s.id);
      const roll = s.roll ? ` · Roll ${s.roll}` : "";
      o.textContent = `ID ${s.id} — ${s.name}${roll}`;
      sel.appendChild(o);
    }
    if (list.length === 0) {
      sel.innerHTML = '<option value="">No students yet — add one first</option>';
    }
  } catch (e) {
    sel.innerHTML = '<option value="">Could not load students</option>';
    console.error(e);
  }
});
