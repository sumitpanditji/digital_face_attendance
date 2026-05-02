import os
import io
import csv
import threading
import datetime
import json
from flask import Flask, render_template, request, jsonify, send_file
from model import train_model_background, extract_embedding_for_image

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STUDENTS_CSV = os.path.join(APP_DIR, "students.csv")
ATTENDANCE_CSV = os.path.join(APP_DIR, "attendance.csv")
DATASET_DIR = os.path.join(APP_DIR, "dataset")
os.makedirs(DATASET_DIR, exist_ok=True)

STUDENT_FIELDS = ["id", "name", "roll", "class", "section", "reg_no", "created_at"]
ATTENDANCE_FIELDS = ["id", "student_id", "name", "timestamp", "event_type"]

COOLDOWN_SECONDS = 120

TRAIN_STATUS_FILE = os.path.join(APP_DIR, "train_status.json")

app = Flask(__name__, static_folder="static", template_folder="templates")


# ---------- CSV helpers ----------
def init_csv():
    if not os.path.exists(STUDENTS_CSV):
        with open(STUDENTS_CSV, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=STUDENT_FIELDS).writeheader()
    if not os.path.exists(ATTENDANCE_CSV):
        with open(ATTENDANCE_CSV, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=ATTENDANCE_FIELDS).writeheader()
    migrate_attendance_csv()


def migrate_attendance_csv():
    if not os.path.exists(ATTENDANCE_CSV) or os.path.getsize(ATTENDANCE_CSV) < 10:
        return
    with open(ATTENDANCE_CSV, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    if "event_type" in fieldnames:
        return
    for r in rows:
        r.setdefault("event_type", "in")
        if not str(r.get("event_type", "")).strip():
            r["event_type"] = "in"
    with open(ATTENDANCE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ATTENDANCE_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: str(r.get(k, "") or "") for k in ATTENDANCE_FIELDS})


def read_students():
    if not os.path.exists(STUDENTS_CSV) or os.path.getsize(STUDENTS_CSV) < 10:
        return []
    with open(STUDENTS_CSV, "r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_students(rows):
    with open(STUDENTS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=STUDENT_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: str(r.get(k, "") or "") for k in STUDENT_FIELDS})


def read_attendance_rows():
    if not os.path.exists(ATTENDANCE_CSV) or os.path.getsize(ATTENDANCE_CSV) < 10:
        return []
    with open(ATTENDANCE_CSV, "r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_attendance(rows):
    with open(ATTENDANCE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ATTENDANCE_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: str(r.get(k, "") or "") for k in ATTENDANCE_FIELDS})


def next_student_id():
    ids = []
    for r in read_students():
        s = str(r.get("id", "")).strip()
        if s.isdigit():
            ids.append(int(s))
    return max(ids, default=0) + 1


def next_attendance_id():
    ids = []
    for r in read_attendance_rows():
        s = str(r.get("id", "")).strip()
        if s.isdigit():
            ids.append(int(s))
    return max(ids, default=0) + 1


def append_student(name, roll, cls, sec, reg_no, created_at):
    sid = next_student_id()
    row = {
        "id": str(sid),
        "name": name,
        "roll": roll,
        "class": cls,
        "section": sec,
        "reg_no": reg_no,
        "created_at": created_at,
    }
    with open(STUDENTS_CSV, "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=STUDENT_FIELDS).writerow(row)
    return sid


def append_attendance(student_id, name, ts, event_type="in"):
    aid = next_attendance_id()
    et = str(event_type).strip().lower()
    if et not in ("in", "out"):
        et = "in"
    row = {
        "id": str(aid),
        "student_id": str(int(student_id)),
        "name": name,
        "timestamp": ts,
        "event_type": et,
    }
    with open(ATTENDANCE_CSV, "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=ATTENDANCE_FIELDS).writerow(row)


def student_name_by_id(sid):
    sid = int(sid)
    for r in read_students():
        try:
            if int(r["id"]) == sid:
                return r["name"]
        except (ValueError, KeyError):
            continue
    return "Unknown"


def ts_to_date(ts):
    if not ts:
        return None
    s = ts.strip().replace("Z", "+00:00")
    if "T" in s:
        return datetime.date.fromisoformat(s[:10])
    return datetime.date.fromisoformat(s[:10])


def parse_ts_utc(ts):
    if not ts:
        return None
    s = ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def format_ts_display(ts_str):
    dt = parse_ts_utc(ts_str)
    if dt is None:
        return ts_str or "—"
    local = dt.astimezone()
    return local.strftime("%d %b %Y · %I:%M %p")


def student_todays_events_chrono(student_id):
    sid = int(student_id)
    today = datetime.date.today()
    rows = []
    for r in read_attendance_rows():
        try:
            rsid = int(str(r.get("student_id", "")).strip() or -1)
        except ValueError:
            continue
        if rsid != sid:
            continue
        d = ts_to_date(r.get("timestamp", ""))
        if d != today:
            continue
        rows.append(r)
    rows.sort(key=lambda x: x.get("timestamp") or "")
    return rows


def next_in_or_out(student_id, now_utc):
    """
    First sighting of the day -> IN.
    Same student within COOLDOWN_SECONDS -> skip (None, False).
    After cooldown: alternate OUT if last was IN, IN if last was OUT.
    """
    rows = student_todays_events_chrono(student_id)
    if not rows:
        return "in", True

    last = rows[-1]
    last_dt = parse_ts_utc(last.get("timestamp"))
    if last_dt is None:
        return "in", True

    delta = (now_utc - last_dt).total_seconds()
    if delta < COOLDOWN_SECONDS:
        return None, False

    last_type = (last.get("event_type") or "in").strip().lower()
    if last_type not in ("in", "out"):
        last_type = "in"
    if last_type == "out":
        return "in", True
    return "out", True


def filter_attendance_for_period(rows, period):
    today = datetime.date.today()
    if period == "daily":
        return [r for r in rows if ts_to_date(r.get("timestamp", "")) == today]
    if period == "weekly":
        start = today - datetime.timedelta(days=7)
        return [r for r in rows if ts_to_date(r.get("timestamp", "")) and ts_to_date(r.get("timestamp", "")) >= start]
    if period == "monthly":
        start = today - datetime.timedelta(days=30)
        return [r for r in rows if ts_to_date(r.get("timestamp", "")) and ts_to_date(r.get("timestamp", "")) >= start]
    return list(rows)


init_csv()


# ---------- Train status helpers ----------
def write_train_status(status_dict):
    with open(TRAIN_STATUS_FILE, "w") as f:
        json.dump(status_dict, f)


def read_train_status():
    if not os.path.exists(TRAIN_STATUS_FILE):
        return {"running": False, "progress": 0, "message": "Not trained"}
    with open(TRAIN_STATUS_FILE, "r") as f:
        return json.load(f)


write_train_status({"running": False, "progress": 0, "message": "No training yet."})


# ---------- Routes ----------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/attendance_stats")
def attendance_stats():
    import pandas as pd

    n_days = 7
    empty_dates = [(datetime.date.today() - datetime.timedelta(days=i)).strftime("%d-%b") for i in range(n_days - 1, -1, -1)]
    if not os.path.exists(ATTENDANCE_CSV) or os.path.getsize(ATTENDANCE_CSV) < 20:
        return jsonify({"dates": empty_dates, "counts": [0] * n_days})
    df = pd.read_csv(ATTENDANCE_CSV)
    if df.empty or "timestamp" not in df.columns:
        return jsonify({"dates": empty_dates, "counts": [0] * n_days})
    df["date"] = pd.to_datetime(df["timestamp"], errors="coerce").dt.date
    df = df.dropna(subset=["date"])
    last_n = [datetime.date.today() - datetime.timedelta(days=i) for i in range(n_days - 1, -1, -1)]
    counts = [int(df[df["date"] == d].shape[0]) for d in last_n]
    dates = [d.strftime("%d-%b") for d in last_n]
    return jsonify({"dates": dates, "counts": counts})


@app.route("/api/dashboard_summary")
def dashboard_summary():
    """Live counts for dashboard stat pills (Okie-style counters)."""
    students_n = len(read_students())
    rows = read_attendance_rows()
    att_n = len(rows)
    today = datetime.date.today()
    today_n = sum(1 for r in rows if ts_to_date(r.get("timestamp", "")) == today)
    model_path = os.path.join(APP_DIR, "model.pkl")
    model_ok = os.path.isfile(model_path) and os.path.getsize(model_path) > 0
    return jsonify(
        {
            "students": students_n,
            "attendance_total": att_n,
            "today_marks": today_n,
            "model_ready": model_ok,
        }
    )


@app.route("/add_student", methods=["GET", "POST"])
def add_student():
    if request.method == "GET":
        return render_template("add_student.html")
    data = request.form
    name = data.get("name", "").strip()
    roll = data.get("roll", "").strip()
    cls = data.get("class", "").strip()
    sec = data.get("sec", "").strip()
    reg_no = data.get("reg_no", "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    now = datetime.datetime.utcnow().isoformat()
    sid = append_student(name, roll, cls, sec, reg_no, now)
    os.makedirs(os.path.join(DATASET_DIR, str(sid)), exist_ok=True)
    return jsonify({"student_id": sid})


@app.route("/upload_face", methods=["POST"])
def upload_face():
    student_id = request.form.get("student_id")
    if not student_id:
        return jsonify({"error": "student_id required"}), 400
    files = request.files.getlist("images[]")
    saved = 0
    folder = os.path.join(DATASET_DIR, student_id)
    if not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    for f in files:
        try:
            fname = f"{datetime.datetime.utcnow().timestamp():.6f}_{saved}.jpg"
            path = os.path.join(folder, fname)
            f.save(path)
            saved += 1
        except Exception as e:
            app.logger.error("save error: %s", e)
    return jsonify({"saved": saved})


def _train_job():
    def progress(p, m):
        write_train_status({"running": True, "progress": p, "message": m})

    try:
        saved = train_model_background(DATASET_DIR, progress)
        if saved:
            write_train_status({"running": False, "progress": 100, "message": "Training complete"})
        else:
            write_train_status(
                {
                    "running": False,
                    "progress": 0,
                    "message": "No training data — add students and capture face photos in dataset folders first.",
                }
            )
    except Exception as e:
        app.logger.exception("training failed")
        write_train_status({"running": False, "progress": 0, "message": f"Training failed: {e}"})


@app.route("/train_model", methods=["GET"])
def train_model_route():
    status = read_train_status()
    if status.get("running"):
        return jsonify({"status": "already_running"}), 202
    write_train_status({"running": True, "progress": 0, "message": "Starting training"})
    t = threading.Thread(target=_train_job)
    t.daemon = True
    t.start()
    return jsonify({"status": "started"}), 202


@app.route("/train_status", methods=["GET"])
def train_status():
    return jsonify(read_train_status())


@app.route("/mark_attendance", methods=["GET"])
def mark_attendance_page():
    return render_template("mark_attendance.html")


@app.route("/manual_attendance", methods=["GET", "POST"])
def manual_attendance():
    """
    Record IN/OUT without camera. Uses numeric Student ID (same as students.csv `id` column).
    Does not apply the 2-minute face-scan cooldown — staff entries are always saved.
    """
    error = None
    success = None
    if request.method == "POST":
        sid_raw = (request.form.get("student_id") or "").strip()
        evt = (request.form.get("event_type") or "in").strip().lower()
        if not sid_raw.isdigit():
            error = "Choose a student from the list (or enter their numeric Student ID)."
        else:
            sid = int(sid_raw)
            name = student_name_by_id(sid)
            if name == "Unknown":
                error = f"No student found with ID {sid}. Check Admin or students.csv — use the Student ID column, not roll number."
            else:
                if evt not in ("in", "out"):
                    evt = "in"
                ts = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
                append_attendance(sid, name, ts, evt)
                success = f"Saved {evt.upper()} for {name} (Student ID {sid})."
    return render_template("manual_attendance.html", error=error, success=success)


@app.route("/recognize_face", methods=["POST"])
def recognize_face():
    if "image" not in request.files:
        return jsonify({"recognized": False, "error": "no_image", "hint": "No photo received."}), 400
    img_file = request.files["image"]
    try:
        emb = extract_embedding_for_image(img_file.stream)
        if emb is None:
            return jsonify(
                {
                    "recognized": False,
                    "error": "no_face_detected",
                    "hint": "No face visible — face the camera with good lighting.",
                }
            ), 200
        from model import load_model_if_exists, predict_with_model

        clf = load_model_if_exists()
        if clf is None:
            return jsonify(
                {
                    "recognized": False,
                    "error": "model_not_trained",
                    "hint": "Train the model from the dashboard after adding student photos.",
                }
            ), 200
        pred_label, conf = predict_with_model(clf, emb)
        if conf < 0.5:
            return jsonify(
                {
                    "recognized": False,
                    "error": "low_confidence",
                    "confidence": float(conf),
                    "hint": "Move closer to the camera or improve lighting.",
                }
            ), 200

        sid = int(pred_label)
        name = student_name_by_id(sid)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        evt, should_record = next_in_or_out(sid, now_utc)

        if not should_record:
            return jsonify(
                {
                    "recognized": True,
                    "skipped": True,
                    "student_id": sid,
                    "name": name,
                    "confidence": float(conf),
                    "hint": "Same person scanned within 2 minutes — wait before the next IN or OUT can be saved.",
                }
            ), 200

        ts = now_utc.isoformat().replace("+00:00", "Z")
        append_attendance(sid, name, ts, evt)
        return jsonify(
            {
                "recognized": True,
                "skipped": False,
                "student_id": sid,
                "name": name,
                "confidence": float(conf),
                "event_type": evt,
                "hint": "Checked IN" if evt == "in" else "Checked OUT",
            }
        ), 200
    except Exception as e:
        app.logger.exception("recognize error")
        return jsonify({"recognized": False, "error": "server_error", "hint": str(e)}), 500


@app.route("/attendance_record", methods=["GET"])
def attendance_record():
    period = request.args.get("period", "all")
    rows = read_attendance_rows()
    rows = filter_attendance_for_period(rows, period)

    def sort_key(r):
        t = r.get("timestamp") or ""
        return t

    rows.sort(key=sort_key, reverse=True)
    rows = rows[:5000]
    records = []
    for r in rows:
        try:
            et = (r.get("event_type") or "in").strip().lower()
            label = "IN" if et != "out" else "OUT"
            records.append(
                {
                    "id": r["id"],
                    "student_id": r["student_id"],
                    "name": r["name"],
                    "when": format_ts_display(r.get("timestamp")),
                    "event": label,
                }
            )
        except KeyError:
            continue
    return render_template("attendance_record.html", records=records, period=period)


@app.route("/download_csv", methods=["GET"])
def download_csv():
    rows = read_attendance_rows()

    def sort_key(r):
        return r.get("timestamp") or ""

    rows.sort(key=sort_key, reverse=True)
    output = io.StringIO()
    output.write("id,student_id,name,timestamp,event_type\n")
    for r in rows:
        rid = str(r.get("id", "")).replace(",", " ")
        sid = str(r.get("student_id", "")).replace(",", " ")
        nam = str(r.get("name", "")).replace(",", " ")
        ts = str(r.get("timestamp", "")).replace(",", " ")
        et = str(r.get("event_type", "in")).replace(",", " ")
        output.write(f"{rid},{sid},{nam},{ts},{et}\n")
    mem = io.BytesIO()
    mem.write(output.getvalue().encode("utf-8"))
    mem.seek(0)
    return send_file(mem, as_attachment=True, download_name="attendance.csv", mimetype="text/csv")


@app.route("/students", methods=["GET"])
def students_list():
    rows = read_students()
    rows.sort(key=lambda r: int(r["id"]) if r.get("id", "").strip().isdigit() else 0, reverse=True)
    data = [
        {
            "id": int(r["id"]),
            "name": r["name"],
            "roll": r.get("roll", ""),
            "class": r.get("class", ""),
            "section": r.get("section", ""),
            "reg_no": r.get("reg_no", ""),
            "created_at": r.get("created_at", ""),
        }
        for r in rows
        if r.get("id", "").strip().isdigit()
    ]
    return jsonify({"students": data})


@app.route("/admin", methods=["GET"])
def admin_page():
    return render_template("admin.html")


@app.route("/auto_attendance", methods=["GET"])
def auto_attendance_page():
    return render_template("auto_attendance.html")


@app.route("/api/attendance_all", methods=["GET"])
def attendance_all_api():
    rows = read_attendance_rows()
    rows.sort(key=lambda r: r.get("timestamp") or "", reverse=True)
    out = []
    for r in rows[:3000]:
        try:
            out.append(
                {
                    "id": int(r["id"]),
                    "student_id": int(str(r.get("student_id", "")).strip() or 0),
                    "name": r.get("name", ""),
                    "timestamp": r.get("timestamp", ""),
                    "when": format_ts_display(r.get("timestamp")),
                    "event_type": (r.get("event_type") or "in").lower(),
                }
            )
        except (ValueError, KeyError):
            continue
    return jsonify({"records": out})


@app.route("/attendance/<int:aid>", methods=["DELETE"])
def delete_attendance_row(aid):
    rows = read_attendance_rows()
    new_rows = []
    found = False
    for r in rows:
        try:
            if int(str(r.get("id", "")).strip() or -1) == aid:
                found = True
                continue
        except ValueError:
            pass
        new_rows.append(r)
    if not found:
        return jsonify({"deleted": False}), 404
    write_attendance(new_rows)
    return jsonify({"deleted": True})


@app.route("/attendance_clear_all", methods=["POST"])
def attendance_clear_all():
    write_attendance([])
    return jsonify({"cleared": True})


@app.route("/students/<int:sid>", methods=["DELETE"])
def delete_student(sid):
    students = read_students()
    students = [r for r in students if not (r.get("id", "").strip().isdigit() and int(r["id"]) == sid)]
    write_students(students)
    att = read_attendance_rows()
    att = [r for r in att if not (r.get("student_id", "").strip().isdigit() and int(r["student_id"]) == sid)]
    write_attendance(att)
    folder = os.path.join(DATASET_DIR, str(sid))
    if os.path.isdir(folder):
        import shutil

        shutil.rmtree(folder, ignore_errors=True)
    return jsonify({"deleted": True})


if __name__ == "__main__":
    app.run(debug=True)
