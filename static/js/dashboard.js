document.addEventListener("DOMContentLoaded", () => {
  const trainBtn = document.getElementById("trainBtn");
  const trainProgress = document.getElementById("trainProgress");
  const trainMsg = document.getElementById("trainMsg");

  async function loadDashboardSummary() {
    const els = {
      students: document.getElementById("statStudents"),
      att: document.getElementById("statAttendance"),
      today: document.getElementById("statToday"),
      model: document.getElementById("statModel"),
      hint: document.getElementById("statModelHint"),
    };
    if (!els.students) return;
    try {
      const res = await fetch("/api/dashboard_summary");
      const d = await res.json();
      els.students.textContent = d.students ?? "0";
      if (els.att) els.att.textContent = d.attendance_total ?? "0";
      if (els.today) els.today.textContent = d.today_marks ?? "0";
      if (!els.model) return;
      if (d.model_ready) {
        els.model.textContent = "Ready";
        els.model.style.background = "linear-gradient(135deg,#0284c7,#0ea5e9)";
        els.model.style.webkitBackgroundClip = "text";
        els.model.style.backgroundClip = "text";
        els.model.style.color = "transparent";
        if (els.hint) els.hint.textContent = "model.pkl present";
      } else {
        els.model.textContent = "Pending";
        els.model.style.background = "none";
        els.model.style.color = "#94a3b8";
        if (els.hint) els.hint.textContent = "Run training";
      }
    } catch (e) {
      console.error(e);
    }
  }
  loadDashboardSummary();

  async function pollStatus() {
    if (!trainProgress || !trainMsg) return null;
    try {
      const res = await fetch("/train_status");
      const data = await res.json();
      trainProgress.style.width = data.progress + "%";
      trainProgress.innerText = data.progress + "%";
      trainMsg.innerText = data.message || "";
      return data;
    } catch (e) {
      console.error(e);
      return null;
    }
  }

  if (trainBtn && trainProgress && trainMsg) {
    trainBtn.addEventListener("click", async () => {
      trainBtn.disabled = true;
      const start = await fetch("/train_model");
      if (!start.ok && start.status !== 202) {
        alert("Failed to start training");
        trainBtn.disabled = false;
        return;
      }
      trainMsg.innerText = "Training started…";
      const timer = setInterval(async () => {
        const s = await pollStatus();
        if (!s) return;
        if (!s.running) {
          clearInterval(timer);
          trainBtn.disabled = false;
          if (s.progress >= 100 && (s.message || "").toLowerCase().includes("complete")) {
            alert("Training completed.");
          } else {
            alert(s.message || "Training stopped.");
          }
          updateChart();
          loadDashboardSummary();
        }
      }, 800);
    });
  }

  const palette = {
    bar: "rgba(2, 132, 199, 0.82)",
    line: "rgba(14, 165, 233, 1)",
    fill: "rgba(14, 165, 233, 0.14)",
    ring: [
      "rgba(3,105,161,0.92)",
      "rgba(2,132,199,0.9)",
      "rgba(14,165,233,0.88)",
      "rgba(56,189,248,0.85)",
      "rgba(96,165,250,0.82)",
      "rgba(59,130,246,0.85)",
      "rgba(125,211,252,0.88)",
    ],
  };

  let chart = null;
  let currentType = "bar";

  async function updateChart(optType) {
    const canvas = document.getElementById("attendanceChart");
    if (!canvas) return;

    if (optType) {
      currentType = optType === "ring" ? "doughnut" : optType;
    }

    const res = await fetch("/attendance_stats");
    const data = await res.json();

    const ctx = canvas.getContext("2d");
    if (chart) {
      chart.destroy();
      chart = null;
    }

    const type = currentType;
    const chartJsType = type === "doughnut" || type === "ring" ? "doughnut" : type;
    chart = new Chart(ctx, {
      type: chartJsType,
      data: {
        labels: data.dates,
        datasets: [buildDataset(type, data.dates, data.counts)],
      },
      options: chartOptions(type),
    });
  }

  function chartOptions(type) {
    const base = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: type === "doughnut" || type === "ring", position: "bottom" },
        tooltip: {
          callbacks: {
            title(items) {
              return items[0]?.label || "";
            },
            label(ctx) {
              const v = ctx.raw;
              return type === "doughnut" || type === "ring" ? ` ${v} marks` : ` Count: ${v}`;
            },
          },
        },
      },
      scales:
        type === "doughnut" || type === "ring"
          ? {}
          : {
              x: {
                grid: { display: false },
                ticks: { maxRotation: 45, minRotation: 0 },
              },
              y: {
                beginAtZero: true,
                ticks: { precision: 0 },
                grid: { color: "rgba(0,0,0,0.06)" },
              },
            },
    };
    return base;
  }

  function buildDataset(type, dates, counts) {
    if (type === "line") {
      return {
        label: "Attendance marks",
        data: counts,
        borderColor: palette.line,
        backgroundColor: palette.fill,
        fill: true,
        tension: 0.35,
        borderWidth: 2,
        pointRadius: 4,
        pointHoverRadius: 6,
      };
    }
    if (type === "doughnut" || type === "ring") {
      return {
        label: "Attendance",
        data: counts,
        backgroundColor: dates.map((_, i) => palette.ring[i % palette.ring.length]),
        borderWidth: 2,
        borderColor: "#fff",
      };
    }
    return {
      label: "Attendance marks",
      data: counts,
      backgroundColor: palette.bar,
      borderRadius: 6,
      borderSkipped: false,
    };
  }

  document.querySelectorAll(".chart-type-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".chart-type-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const t = btn.getAttribute("data-chart") || "bar";
      updateChart(t);
    });
  });

  updateChart("bar");
  setInterval(() => updateChart(), 15000);
});
