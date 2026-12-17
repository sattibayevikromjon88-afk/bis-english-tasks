"""SQLite ma'lumotlar bazasi. Barcha so'rovlar parametrli (SQL injection'dan himoya)."""
import json
import sqlite3
from contextlib import closing

import config
from utils import hash_password, verify_password, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS teachers(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER UNIQUE NOT NULL,
    full_name TEXT,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    login TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    telegram_id INTEGER UNIQUE,
    group_id INTEGER REFERENCES groups(id),
    status TEXT NOT NULL DEFAULT 'pending',
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    audio_file_id TEXT,
    audio_kind TEXT,
    image_file_id TEXT,
    image_kind TEXT,
    media_json TEXT,
    questions_json TEXT,
    max_score REAL NOT NULL,
    target_type TEXT NOT NULL DEFAULT 'all',
    target_group_id INTEGER REFERENCES groups(id),
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS assignment_targets(
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    PRIMARY KEY(assignment_id, student_id)
);
CREATE TABLE IF NOT EXISTS submissions(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    text_answer TEXT,
    voice_file_id TEXT,
    answers_json TEXT,
    answer_file_id TEXT,
    answer_kind TEXT,
    status TEXT NOT NULL DEFAULT 'submitted',
    submitted_at TEXT NOT NULL,
    UNIQUE(assignment_id, student_id)
);
CREATE TABLE IF NOT EXISTS scores(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER UNIQUE NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    score REAL NOT NULL,
    max_score REAL NOT NULL,
    graded_by INTEGER,
    graded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    teacher_id INTEGER,
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings(
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _conn():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def q(sql, params=(), one=False):
    with closing(_conn()) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchone() if one else cur.fetchall()


def x(sql, params=()):
    with closing(_conn()) as conn:
        with conn:
            return conn.execute(sql, params).lastrowid


def init_db():
    with closing(_conn()) as conn:
        with conn:
            conn.executescript(SCHEMA)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(assignments)")}
            for col in ("image_file_id", "image_kind", "media_json"):  # eski bazani yangilash
                if col not in cols:
                    conn.execute(f"ALTER TABLE assignments ADD COLUMN {col} TEXT")
            scols = {r[1] for r in conn.execute("PRAGMA table_info(submissions)")}
            for col in ("answer_file_id", "answer_kind"):
                if col not in scols:
                    conn.execute(f"ALTER TABLE submissions ADD COLUMN {col} TEXT")
            if "seen" not in scols:  # o'qituvchi "Tekshirish"ni bosib ochgan javoblar
                conn.execute("ALTER TABLE submissions ADD COLUMN seen INTEGER NOT NULL DEFAULT 0")
    if not q("SELECT id FROM groups LIMIT 1", one=True):
        x("INSERT INTO groups(name, created_at) VALUES(?,?)", ("Umumiy", now()))


# ---------- Sozlamalar ----------
def get_setting(key):
    row = q("SELECT value FROM settings WHERE key=?", (key,), one=True)
    return row["value"] if row else None


def set_setting(key, value):
    x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
      (key, str(value)))


# ---------- O'qituvchilar / guruhlar ----------
def upsert_teacher(telegram_id, name=None):
    x("INSERT OR IGNORE INTO teachers(telegram_id, full_name, added_at) VALUES(?,?,?)",
      (telegram_id, name, now()))
    if name:
        x("UPDATE teachers SET full_name=? WHERE telegram_id=?", (name, telegram_id))


def list_groups():
    return q("SELECT * FROM groups ORDER BY name")


def get_group(group_id):
    return q("SELECT * FROM groups WHERE id=?", (group_id,), one=True)


def add_group(name):
    try:
        return x("INSERT INTO groups(name, created_at) VALUES(?,?)", (name, now()))
    except sqlite3.IntegrityError:
        raise ValueError("Bunday guruh bor")


# ---------- O'quvchilar ----------
def create_student(full_name, login, password, group_id, telegram_id=None, status="pending"):
    if telegram_id is not None:
        # rad etilgan/o'chirilgan eski yozuvdan Telegram ID ni bo'shatamiz
        x("UPDATE students SET telegram_id=NULL WHERE telegram_id=? AND status IN ('rejected','removed')",
          (telegram_id,))
    try:
        return x(
            "INSERT INTO students(full_name, login, password_hash, telegram_id, group_id, status, registered_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (full_name, login, hash_password(password), telegram_id, group_id, status, now()),
        )
    except sqlite3.IntegrityError:
        raise ValueError("Bu login yoki Telegram akkaunt band")


def get_student(student_id):
    return q("SELECT s.*, g.name AS group_name FROM students s LEFT JOIN groups g ON g.id=s.group_id "
             "WHERE s.id=?", (student_id,), one=True)


def get_student_by_tg(telegram_id):
    return q("SELECT s.*, g.name AS group_name FROM students s LEFT JOIN groups g ON g.id=s.group_id "
             "WHERE s.telegram_id=?", (telegram_id,), one=True)


def get_student_by_login(login):
    return q("SELECT * FROM students WHERE login=?", (login,), one=True)


def authenticate(login, password):
    row = get_student_by_login(login)
    if row and verify_password(password, row["password_hash"]):
        return row
    return None


def bind_telegram(student_id, telegram_id):
    try:
        x("UPDATE students SET telegram_id=? WHERE id=?", (telegram_id, student_id))
        return True
    except sqlite3.IntegrityError:
        return False


def unbind_telegram(student_id):
    x("UPDATE students SET telegram_id=NULL WHERE id=?", (student_id,))


def set_student_status(student_id, status):
    x("UPDATE students SET status=? WHERE id=?", (status, student_id))
    if status in ("removed", "rejected"):
        x("UPDATE students SET telegram_id=NULL WHERE id=?", (student_id,))


def list_students(status="approved"):
    return q("SELECT s.*, g.name AS group_name FROM students s LEFT JOIN groups g ON g.id=s.group_id "
             "WHERE s.status=? ORDER BY s.full_name", (status,))


def student_summary(student_id):
    row = q("SELECT COUNT(*) AS n, AVG(sc.score*100.0/sc.max_score) AS avg FROM submissions s "
            "LEFT JOIN scores sc ON sc.submission_id=s.id WHERE s.student_id=?", (student_id,), one=True)
    return {"count": row["n"], "avg": row["avg"]}


# ---------- Topshiriqlar ----------
def create_assignment(a_type, title, content, creator_tg, max_score, questions=None,
                      audio_file_id=None, audio_kind=None, image_file_id=None, image_kind=None, media=None, target_type="all",
                      target_group_id=None, target_student_ids=()):
    aid = x(
        "INSERT INTO assignments(type,title,content,audio_file_id,audio_kind,image_file_id,image_kind,media_json,"
        "questions_json,max_score,target_type,target_group_id,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (a_type, title, content, audio_file_id, audio_kind, image_file_id, image_kind,
         json.dumps(media, ensure_ascii=False) if media else None,
         json.dumps(questions, ensure_ascii=False) if questions else None,
         max_score, target_type, target_group_id, creator_tg, now()),
    )
    for sid in target_student_ids:
        x("INSERT OR IGNORE INTO assignment_targets(assignment_id, student_id) VALUES(?,?)", (aid, sid))
    return aid


def get_assignment(assignment_id):
    return q("SELECT * FROM assignments WHERE id=? AND is_active=1", (assignment_id,), one=True)


_VISIBLE = (
    "(a.target_type='all' OR (a.target_type='group' AND a.target_group_id=?) OR "
    "(a.target_type='selected' AND EXISTS(SELECT 1 FROM assignment_targets t "
    "WHERE t.assignment_id=a.id AND t.student_id=?)))"
)


def visible_assignments(student, a_type):
    return q(f"SELECT a.* FROM assignments a WHERE a.type=? AND a.is_active=1 AND {_VISIBLE} "
             "ORDER BY a.id DESC LIMIT 20", (a_type, student["group_id"], student["id"]))


def can_access(student, assignment):
    row = q(f"SELECT 1 FROM assignments a WHERE a.id=? AND a.is_active=1 AND {_VISIBLE}",
            (assignment["id"], student["group_id"], student["id"]), one=True)
    return row is not None


def recipients_for(assignment):
    base = "SELECT * FROM students WHERE status='approved' AND telegram_id IS NOT NULL"
    t = assignment["target_type"]
    if t == "group":
        return q(base + " AND group_id=?", (assignment["target_group_id"],))
    if t == "selected":
        return q(base + " AND id IN (SELECT student_id FROM assignment_targets WHERE assignment_id=?)",
                 (assignment["id"],))
    return q(base)


# ---------- Javoblar / ballar ----------
def get_submission(assignment_id, student_id):
    return q("SELECT * FROM submissions WHERE assignment_id=? AND student_id=?",
             (assignment_id, student_id), one=True)


def get_submission_full(sub_id):
    return q(
        "SELECT s.*, a.type, a.title, a.content, a.questions_json, a.max_score AS a_max, "
        "a.image_file_id, a.image_kind, "
        "st.full_name, st.login, st.telegram_id AS st_tg, sc.score, sc.max_score AS sc_max "
        "FROM submissions s JOIN assignments a ON a.id=s.assignment_id "
        "JOIN students st ON st.id=s.student_id LEFT JOIN scores sc ON sc.submission_id=s.id "
        "WHERE s.id=?", (sub_id,), one=True)


def create_submission(assignment_id, student_id, text_answer=None, voice_file_id=None,
                      answers=None, status="submitted", answer_file_id=None, answer_kind=None):
    """Takroriy yuborishda ValueError ko'taradi."""
    try:
        return x(
            "INSERT INTO submissions(assignment_id,student_id,text_answer,voice_file_id,answers_json,"
            "answer_file_id,answer_kind,status,submitted_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (assignment_id, student_id, text_answer, voice_file_id,
             json.dumps(answers) if answers is not None else None, answer_file_id, answer_kind, status, now()))
    except sqlite3.IntegrityError:
        raise ValueError("Bu topshiriq allaqachon topshirilgan")


def save_score(sub_id, score, max_score, graded_by=None):
    x("INSERT INTO scores(submission_id,score,max_score,graded_by,graded_at) VALUES(?,?,?,?,?) "
      "ON CONFLICT(submission_id) DO UPDATE SET score=excluded.score, max_score=excluded.max_score, "
      "graded_by=excluded.graded_by, graded_at=excluded.graded_at",
      (sub_id, score, max_score, graded_by, now()))
    x("UPDATE submissions SET status='graded' WHERE id=?", (sub_id,))


def grade_submission(sub_id, teacher_tg, score, max_score, comment):
    save_score(sub_id, score, max_score, teacher_tg)
    if comment:
        x("INSERT INTO feedback(submission_id,teacher_id,comment,created_at) VALUES(?,?,?,?)",
          (sub_id, teacher_tg, comment, now()))


def get_feedback(sub_id):
    row = q("SELECT comment FROM feedback WHERE submission_id=? ORDER BY id DESC LIMIT 1",
            (sub_id,), one=True)
    return row["comment"] if row else None


def ungraded_submissions():
    return q("SELECT s.id, a.type, a.title, st.full_name FROM submissions s "
             "JOIN assignments a ON a.id=s.assignment_id JOIN students st ON st.id=s.student_id "
             "WHERE s.status='submitted' "
             "ORDER BY s.id LIMIT 40")


def ungraded_counts_by_type():
    """{tur: (tekshirilmagan, jami)} — javobi bor barcha turlar."""
    return {r["type"]: (r["u"], r["c"]) for r in q(
        "SELECT a.type, COUNT(*) c, SUM(s.status='submitted' AND s.seen=0) u FROM submissions s "
        "JOIN assignments a ON a.id=s.assignment_id GROUP BY a.type")}


def ungraded_assignments(type_):
    """Javobi bor topshiriqlar: tekshirilmaganlari bor topshiriqlar yuqorida."""
    return q("SELECT a.id, a.title, COUNT(*) c, SUM(s.status='submitted' AND s.seen=0) u FROM submissions s "
             "JOIN assignments a ON a.id=s.assignment_id WHERE a.type=? GROUP BY a.id "
             "ORDER BY (SUM(s.status='submitted' AND s.seen=0)>0) DESC, a.id DESC LIMIT 40", (type_,))


def ungraded_for_assignment(assignment_id):
    """Tekshirilmagan javoblar birinchi, keyin tekshirilganlar (ballari bilan)."""
    return q("SELECT s.id, s.status, s.seen, a.type, a.title, st.full_name, sc.score, sc.max_score "
             "FROM submissions s JOIN assignments a ON a.id=s.assignment_id "
             "JOIN students st ON st.id=s.student_id LEFT JOIN scores sc ON sc.submission_id=s.id "
             "WHERE a.id=? ORDER BY (s.status='submitted' AND s.seen=0) DESC, st.full_name LIMIT 60", (assignment_id,))


def mark_seen(sub_id):
    x("UPDATE submissions SET seen=1 WHERE id=?", (sub_id,))


SKILLS = ("speaking", "reading", "listening", "writing")


def skills_report():
    """Har bir tasdiqlangan o'quvchi uchun har bir skill bo'yicha {skill: (topshirgan, jami, tekshirilmagan)}."""
    out = []
    studs = q("SELECT st.*, g.name AS group_name FROM students st LEFT JOIN groups g ON g.id=st.group_id "
              "WHERE st.status='approved' ORDER BY g.name, st.full_name")
    for st in studs:
        skills = {}
        for t in SKILLS:
            total = q(f"SELECT COUNT(*) c FROM assignments a WHERE a.type=? AND a.is_active=1 AND {_VISIBLE}",
                      (t, st["group_id"], st["id"]), one=True)["c"]
            done = q(f"SELECT COUNT(*) c FROM submissions s JOIN assignments a ON a.id=s.assignment_id "
                     f"WHERE s.student_id=? AND a.type=? AND a.is_active=1 AND {_VISIBLE}",
                     (st["id"], t, st["group_id"], st["id"]), one=True)["c"]
            unchecked = q(f"SELECT COUNT(*) c FROM submissions s JOIN assignments a ON a.id=s.assignment_id "
                          f"WHERE s.student_id=? AND a.type=? AND a.is_active=1 AND {_VISIBLE} "
                          f"AND s.status='submitted' AND s.seen=0",
                          (st["id"], t, st["group_id"], st["id"]), one=True)["c"]
            skills[t] = (done, total, unchecked)
        out.append({"name": st["full_name"], "group": st["group_name"] or "—", "skills": skills})
    return out


def student_results(student_id, limit=30):
    return q("SELECT s.id, s.status, s.submitted_at, a.type, a.title, sc.score, sc.max_score "
             "FROM submissions s JOIN assignments a ON a.id=s.assignment_id "
             "LEFT JOIN scores sc ON sc.submission_id=s.id WHERE s.student_id=? "
             "ORDER BY s.id DESC LIMIT ?", (student_id, limit))


def stats():
    out = {
        "students": q("SELECT COUNT(*) c FROM students WHERE status='approved'", one=True)["c"],
        "pending": q("SELECT COUNT(*) c FROM students WHERE status='pending'", one=True)["c"],
        "assignments": {r["type"]: r["c"] for r in q(
            "SELECT type, COUNT(*) c FROM assignments WHERE is_active=1 GROUP BY type")},
        "submissions": q("SELECT COUNT(*) c FROM submissions", one=True)["c"],
        "to_check": q("SELECT COUNT(*) c FROM submissions WHERE status='submitted' AND seen=0", one=True)["c"],
        "avg": {r["type"]: r["avg"] for r in q(
            "SELECT a.type, AVG(sc.score*100.0/sc.max_score) avg FROM scores sc "
            "JOIN submissions s ON s.id=sc.submission_id JOIN assignments a ON a.id=s.assignment_id "
            "GROUP BY a.type")},
        "top": q("SELECT st.full_name, AVG(sc.score*100.0/sc.max_score) avg, COUNT(*) n FROM scores sc "
                 "JOIN submissions s ON s.id=sc.submission_id JOIN students st ON st.id=s.student_id "
                 "WHERE st.status='approved' GROUP BY st.id ORDER BY avg DESC LIMIT 5"),
    }
    return out
