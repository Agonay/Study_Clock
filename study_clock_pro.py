# study_clock_pro.py
# Windows desktop study tracker with:
# - Discord-like dark theme (pure Tkinter/ttk)
# - Pause/Resume the SAME session
# - Subject & Chapters configurator
# - Study hour goal (weekly)
# - Dashboard with charts (Matplotlib optional)
#
# DB: SQLite file 'study_pro.db' in working folder.

import os, time, sqlite3, datetime, math
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

# Optional charts
HAS_MPL = True
try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
except Exception:
    HAS_MPL = False

DB_FILE = "study_pro.db"




#### ---------- DB LAYER ----------
def db():
    return sqlite3.connect(DB_FILE)

def init_db():
    con = db()
    c = con.cursor()

    # subjects & chapters
    c.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            color TEXT DEFAULT '#5865F2'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS chapters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            order_index INTEGER DEFAULT 0,
            UNIQUE(subject_id, name),
            FOREIGN KEY(subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        )
    """)

    # sessions: we support running/paused/completed with accumulated seconds
    c.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_ts TEXT NOT NULL,
            last_start_ts REAL,
            end_ts REAL,
            status TEXT NOT NULL DEFAULT 'idle', -- running | paused | completed
            accum_sec INTEGER NOT NULL DEFAULT 0,
            subject_id INTEGER,
            chapter_id INTEGER,
            notes TEXT,
            FOREIGN KEY(subject_id) REFERENCES subjects(id),
            FOREIGN KEY(chapter_id) REFERENCES chapters(id)
        )
    """)

    # settings
    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    # default weekly goal (hours)
    c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('weekly_goal_hours','5')")
    con.commit()
    con.close()

def get_weekly_goal_hours():
    con = db(); c = con.cursor()
    c.execute("SELECT value FROM settings WHERE key='weekly_goal_hours'")
    v = c.fetchone()
    con.close()
    try:
        return float(v[0]) if v else 5.0
    except:
        return 5.0

def set_weekly_goal_hours(h):
    con = db(); c = con.cursor()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('weekly_goal_hours',?)", (str(h),))
    con.commit(); con.close()

def list_subjects():
    con = db(); c = con.cursor()
    c.execute("SELECT id,name,color FROM subjects ORDER BY name")
    rows = c.fetchall()
    con.close()
    return rows

def list_chapters(subject_id):
    con = db(); c = con.cursor()
    c.execute("SELECT id,name,order_index FROM chapters WHERE subject_id=? ORDER BY order_index,name", (subject_id,))
    rows = c.fetchall()
    con.close()
    return rows

def create_subject(name, color="#5865F2"):
    con = db(); c = con.cursor()
    c.execute("INSERT INTO subjects(name,color) VALUES(?,?)", (name.strip(), color))
    con.commit(); con.close()

def rename_subject(subject_id, new_name):
    con = db(); c = con.cursor()
    c.execute("UPDATE subjects SET name=? WHERE id=?", (new_name.strip(), subject_id))
    con.commit(); con.close()

def delete_subject(subject_id):
    con = db(); c = con.cursor()
    # delete cascades chapters, sessions keep subject_id but that's okay; or set to NULL
    c.execute("DELETE FROM subjects WHERE id=?", (subject_id,))
    # also null sessions' subject/chapters referencing this
    c.execute("UPDATE sessions SET subject_id=NULL, chapter_id=NULL WHERE subject_id=?", (subject_id,))
    con.commit(); con.close()

def add_chapter(subject_id, name, order_index=None):
    if order_index is None:
        order_index = 0
    con = db(); c = con.cursor()
    c.execute("INSERT INTO chapters(subject_id,name,order_index) VALUES(?,?,?)", (subject_id, name.strip(), order_index))
    con.commit(); con.close()

def rename_chapter(chapter_id, new_name):
    con = db(); c = con.cursor()
    c.execute("UPDATE chapters SET name=? WHERE id=?", (new_name.strip(), chapter_id))
    con.commit(); con.close()

def delete_chapter(chapter_id):
    con = db(); c = con.cursor()
    c.execute("DELETE FROM chapters WHERE id=?", (chapter_id,))
    c.execute("UPDATE sessions SET chapter_id=NULL WHERE chapter_id=?", (chapter_id,))
    con.commit(); con.close()

def get_running_session():
    con = db(); c = con.cursor()
    c.execute("SELECT id,created_ts,last_start_ts,end_ts,status,accum_sec,subject_id,chapter_id,notes FROM sessions WHERE status='running' ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    con.close()
    return row

def get_paused_latest():
    con = db(); c = con.cursor()
    c.execute("SELECT id,created_ts,last_start_ts,end_ts,status,accum_sec,subject_id,chapter_id,notes FROM sessions WHERE status='paused' ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    con.close(); return row

def start_new_session(subject_id=None, chapter_id=None, notes=""):
    now = time.time()
    con = db(); c = con.cursor()
    c.execute("""INSERT INTO sessions(created_ts,last_start_ts,status,accum_sec,subject_id,chapter_id,notes)
                 VALUES (?,?,?,?,?,?,?)""",
              (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), now, 'running', 0, subject_id, chapter_id, notes))
    con.commit()
    sid = c.lastrowid
    con.close()
    return sid

def update_session_fields(session_id, **fields):
    keys = ", ".join([f"{k}=?" for k in fields.keys()])
    vals = list(fields.values())
    vals.append(session_id)
    con = db(); c = con.cursor()
    c.execute(f"UPDATE sessions SET {keys} WHERE id=?", vals)
    con.commit(); con.close()

def list_recent_sessions(limit=100):
    con = db(); c = con.cursor()
    c.execute("""
        SELECT s.id, s.created_ts, s.status, s.accum_sec, s.last_start_ts, s.end_ts,
               subj.name, chap.name
        FROM sessions s
        LEFT JOIN subjects subj ON subj.id=s.subject_id
        LEFT JOIN chapters chap ON chap.id=s.chapter_id
        ORDER BY s.id DESC LIMIT ?
    """, (limit,))
    rows = c.fetchall()
    con.close()
    return rows

def export_all_csv(path):
    con = db(); c = con.cursor()
    c.execute("""
        SELECT s.id, s.created_ts, s.status, s.accum_sec, s.last_start_ts, s.end_ts,
               subj.name as subject, chap.name as chapter, s.notes
        FROM sessions s
        LEFT JOIN subjects subj ON subj.id=s.subject_id
        LEFT JOIN chapters chap ON chap.id=s.chapter_id
        ORDER BY s.id
    """)
    rows = c.fetchall()
    con.close()
    import csv
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id","created_ts","status","accum_sec","last_start_ts","end_ts","subject","chapter","notes"])
        w.writerows(rows)

def seconds_between(ts1, ts2):
    return max(0, int(ts2 - ts1))

#### ---------- THEME ----------
# Discord-ish dark palette
BG = "#2b2d31"     # app background
SURF = "#1e1f22"   # cards
FG = "#e3e5e8"     # text
MUTED = "#b5bac1"
ACCENT = "#5865F2" # blurple
ACCENT_HL = "#4752C4"
DANGER = "#ED4245"
SUCCESS = "#23A55A"

def apply_theme(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    root.configure(bg=BG)

    # General
    style.configure(".", background=BG, foreground=FG, fieldbackground=SURF)

    # Frames
    style.configure("Card.TFrame", background=SURF, relief="flat")
    style.configure("BG.TFrame", background=BG)

    # Labels/Entries
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("Inv.TLabel", background=SURF, foreground=FG)
    style.configure("TEntry", fieldbackground=SURF, foreground=FG, bordercolor=SURF, lightcolor=SURF, darkcolor=SURF)
    style.map("TEntry", focusbackground=[("focus", ACCENT)], fieldbackground=[("disabled", "#3a3c41")])

    # Combobox
    style.configure("TCombobox", fieldbackground=SURF, background=SURF, foreground=FG, arrowcolor=FG)
    style.map("TCombobox", fieldbackground=[("readonly", SURF)])

    # Buttons
    style.configure("Accent.TButton", background=ACCENT, foreground="white", borderwidth=0, focusthickness=3, focuscolor=ACCENT)
    style.map("Accent.TButton", background=[("pressed", ACCENT_HL), ("active", ACCENT_HL)])
    style.configure("Danger.TButton", background=DANGER, foreground="white", borderwidth=0)
    style.map("Danger.TButton", background=[("pressed", "#c03537"), ("active", "#c03537")])
    style.configure("TButton", background="#3a3c41", foreground=FG, borderwidth=0)
    style.map("TButton", background=[("pressed", "#4a4d55"), ("active", "#4a4d55")])

    # Treeview
    style.configure("Treeview", background=SURF, fieldbackground=SURF, foreground=FG, rowheight=26, bordercolor=SURF)
    style.configure("Treeview.Heading", background="#3a3c41", foreground=FG)
    style.map("Treeview", background=[("selected", ACCENT_HL)], foreground=[("selected", "white")])

    # Notebook (tabs)
    style.configure("TNotebook", background=BG, tabmargins=[6,6,6,0])
    style.configure("TNotebook.Tab", background="#3a3c41", foreground=FG, padding=[12,6])
    style.map("TNotebook.Tab", background=[("selected", SURF)], foreground=[("selected", FG)])

#### ---------- UTIL ----------
def fmt_dur(sec):
    sec = max(0, int(sec))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"

def start_of_week(dt=None):
    if dt is None: dt = datetime.datetime.now()
    # Monday as start
    start = dt - datetime.timedelta(days=dt.weekday())
    return datetime.datetime(start.year, start.month, start.day)

def start_of_day(dt=None):
    if dt is None: dt = datetime.datetime.now()
    return datetime.datetime(dt.year, dt.month, dt.day)

def start_of_month(dt=None):
    if dt is None: dt = datetime.datetime.now()
    return datetime.datetime(dt.year, dt.month, 1)

#### ---------- UI WINDOWS ----------
class SubjectManager(tk.Toplevel):
    def __init__(self, master, refresh_callback):
        super().__init__(master)
        self.title("Subjects & Chapters")
        self.configure(bg=BG)
        self.geometry("720x420")
        self.refresh_callback = refresh_callback
        self.build()

    def build(self):
        container = ttk.Frame(self, style="BG.TFrame")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        # Left: subjects list
        left = ttk.Frame(container, style="Card.TFrame", padding=10)
        left.pack(side="left", fill="both", expand=False)
        ttk.Label(left, text="Subjects", style="Inv.TLabel").pack(anchor="w")

        self.subj_list = tk.Listbox(left, bg=SURF, fg=FG, highlightthickness=0, selectbackground=ACCENT_HL, relief="flat")
        self.subj_list.pack(fill="both", expand=True, pady=(6,6))
        self.subj_list.bind("<<ListboxSelect>>", self.on_subject_select)

        btns = ttk.Frame(left, style="Card.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Add", style="Accent.TButton", command=self.add_subject).pack(side="left", padx=(0,6))
        ttk.Button(btns, text="Rename", command=self.rename_subject).pack(side="left", padx=6)
        ttk.Button(btns, text="Delete", style="Danger.TButton", command=self.delete_subject).pack(side="left", padx=6)

        # Right: chapters for selected subject
        right = ttk.Frame(container, style="Card.TFrame", padding=10)
        right.pack(side="left", fill="both", expand=True, padx=(12,0))
        self.chapters_label = ttk.Label(right, text="Chapters", style="Inv.TLabel")
        self.chapters_label.pack(anchor="w")

        self.chap_list = tk.Listbox(right, bg=SURF, fg=FG, highlightthickness=0, selectbackground=ACCENT_HL, relief="flat")
        self.chap_list.pack(fill="both", expand=True, pady=(6,6))
        cbtns = ttk.Frame(right, style="Card.TFrame")
        cbtns.pack(fill="x")
        ttk.Button(cbtns, text="Add", style="Accent.TButton", command=self.add_chapter).pack(side="left", padx=(0,6))
        ttk.Button(cbtns, text="Rename", command=self.rename_chapter).pack(side="left", padx=6)
        ttk.Button(cbtns, text="Delete", style="Danger.TButton", command=self.delete_chapter).pack(side="left", padx=6)

        # Goal
        goal_frame = ttk.Frame(container, style="Card.TFrame", padding=10)
        goal_frame.pack(side="left", fill="y", expand=False, padx=(12,0))
        ttk.Label(goal_frame, text="Weekly Goal (hours)", style="Inv.TLabel").pack(anchor="w")
        self.goal_var = tk.StringVar(value=str(get_weekly_goal_hours()))
        ttk.Entry(goal_frame, textvariable=self.goal_var, width=8).pack(anchor="w", pady=6)
        ttk.Button(goal_frame, text="Save Goal", command=self.save_goal, style="Accent.TButton").pack(anchor="w")

        self.refresh_subjects()

    def refresh_subjects(self):
        self.subj_list.delete(0, tk.END)
        self.subjects = list_subjects()
        for sid, name, color in self.subjects:
            self.subj_list.insert(tk.END, name)
        self.chap_list.delete(0, tk.END)

    def get_selected_subject(self):
        sel = self.subj_list.curselection()
        if not sel: return None
        idx = sel[0]
        return self.subjects[idx]

    def on_subject_select(self, evt=None):
        self.chap_list.delete(0, tk.END)
        selected = self.get_selected_subject()
        if not selected: return
        sid, name, _ = selected
        self.chapters_label.config(text=f"Chapters — {name}")
        self.chapters = list_chapters(sid)
        for cid, cname, _ in self.chapters:
            self.chap_list.insert(tk.END, cname)

    def add_subject(self):
        name = simpledialog.askstring("New Subject", "Subject name:", parent=self)
        if not name: return
        try:
            create_subject(name)
            self.refresh_subjects()
            self.refresh_callback()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Subject name must be unique.")

    def rename_subject(self):
        sel = self.get_selected_subject()
        if not sel: return
        sid, old, _ = sel
        new = simpledialog.askstring("Rename Subject", "New name:", initialvalue=old, parent=self)
        if not new or new.strip()==old: return
        try:
            rename_subject(sid, new)
            self.refresh_subjects()
            self.refresh_callback()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Subject name must be unique.")

    def delete_subject(self):
        sel = self.get_selected_subject()
        if not sel: return
        sid, name, _ = sel
        if messagebox.askyesno("Delete", f"Delete subject '{name}' and its chapters?"):
            delete_subject(sid)
            self.refresh_subjects()
            self.refresh_callback()

    def get_selected_chapter(self):
        sel = self.chap_list.curselection()
        if not sel: return None
        idx = sel[0]
        return self.chapters[idx]

    def add_chapter(self):
        sel = self.get_selected_subject()
        if not sel: return
        sid, _, _ = sel
        name = simpledialog.askstring("New Chapter", "Chapter name:", parent=self)
        if not name: return
        try:
            add_chapter(sid, name)
            self.on_subject_select()
            self.refresh_callback()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Chapter name must be unique within the subject.")

    def rename_chapter(self):
        ch = self.get_selected_chapter()
        if not ch: return
        cid, old, _ = ch
        new = simpledialog.askstring("Rename Chapter", "New name:", initialvalue=old, parent=self)
        if not new or new.strip()==old: return
        try:
            rename_chapter(cid, new)
            self.on_subject_select()
            self.refresh_callback()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Duplicate chapter name in this subject.")

    def delete_chapter(self):
        ch = self.get_selected_chapter()
        if not ch: return
        cid, name, _ = ch
        if messagebox.askyesno("Delete", f"Delete chapter '{name}'? (sessions keep time, chapter unset)"):
            delete_chapter(cid)
            self.on_subject_select()
            self.refresh_callback()

    def save_goal(self):
        try:
            val = float(self.goal_var.get())
            if val < 0: raise ValueError
            set_weekly_goal_hours(val)
            messagebox.showinfo("Saved", "Weekly goal updated.")
            self.refresh_callback()
        except:
            messagebox.showerror("Error", "Enter a valid non-negative number.")


class Dashboard(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Dashboard")
        self.configure(bg=BG)
        self.geometry("860x540")
        self.build()
        self.refresh()

    def build(self):
        wrap = ttk.Notebook(self)
        wrap.pack(fill="both", expand=True, padx=12, pady=12)

        self.tab_summary = ttk.Frame(wrap, style="BG.TFrame")
        self.tab_subjects = ttk.Frame(wrap, style="BG.TFrame")
        wrap.add(self.tab_summary, text="Summary")
        wrap.add(self.tab_subjects, text="By Subject")

        # Summary cards
        self.sum_frame = ttk.Frame(self.tab_summary, style="BG.TFrame")
        self.sum_frame.pack(fill="both", expand=True)

        self.lbl_today = ttk.Label(self.sum_frame, text="", style="TLabel", font=("Segoe UI", 12, "bold"))
        self.lbl_week = ttk.Label(self.sum_frame, text="", style="TLabel", font=("Segoe UI", 12, "bold"))
        self.lbl_month = ttk.Label(self.sum_frame, text="", style="TLabel", font=("Segoe UI", 12, "bold"))
        for w in (self.lbl_today, self.lbl_week, self.lbl_month):
            w.pack(anchor="w", pady=4)

        # Charts (if MPL)
        if HAS_MPL:
            self.fig1 = Figure(figsize=(5,2.6), dpi=100)
            self.ax1 = self.fig1.add_subplot(111)
            self.canvas1 = FigureCanvasTkAgg(self.fig1, master=self.tab_summary)
            self.canvas1.get_tk_widget().pack(fill="both", expand=True, pady=8)

            self.fig2 = Figure(figsize=(5,2.6), dpi=100)
            self.ax2 = self.fig2.add_subplot(111)
            self.canvas2 = FigureCanvasTkAgg(self.fig2, master=self.tab_subjects)
            self.canvas2.get_tk_widget().pack(fill="both", expand=True, pady=8)
        else:
            ttk.Label(self.tab_summary, text="(Install matplotlib for charts)", foreground=MUTED).pack(anchor="w", padx=6, pady=6)
            ttk.Label(self.tab_subjects, text="(Install matplotlib for charts)", foreground=MUTED).pack(anchor="w", padx=6, pady=6)

    def refresh(self):
        # compute totals
        now = time.time()
        con = db(); c = con.cursor()
        c.execute("SELECT status, accum_sec, last_start_ts, subject_id FROM sessions")
        rows = c.fetchall()
        con.close()

        def effective_sec(status, acc, last):
            if status == "running" and last:
                return acc + seconds_between(last, now)
            return acc

        # today / week / month
        sod = start_of_day().timestamp()
        sow = start_of_week().timestamp()
        som = start_of_month().timestamp()

        today = 0; week = 0; month = 0

        # For subject aggregation (week)
        sub_secs = {}

        con = db(); c = con.cursor()
        c.execute("""
            SELECT s.id, s.status, s.accum_sec, s.last_start_ts, s.created_ts, s.subject_id, subj.name
            FROM sessions s
            LEFT JOIN subjects subj ON subj.id=s.subject_id
        """)
        sessions = c.fetchall()
        con.close()

        for sid, status, acc, last, created_ts, subj_id, subj_name in sessions:
            sec = effective_sec(status, acc, last)
            # we attribute by created_ts date bucket (simple, fast)
            try:
                created_dt = datetime.datetime.strptime(created_ts, "%Y-%m-%d %H:%M:%S")
            except:
                created_dt = datetime.datetime.now()
            ts = created_dt.timestamp()
            if ts >= sod: today += sec
            if ts >= sow: week += sec
            if ts >= som: month += sec
            if ts >= sow:
                key = subj_name or "(No Subject)"
                sub_secs[key] = sub_secs.get(key, 0) + sec

        goal_h = get_weekly_goal_hours()
        goal_s = goal_h * 3600
        pct = 0 if goal_s <= 0 else min(100, int(week * 100 / goal_s))

        self.lbl_today.config(text=f"Today: {fmt_dur(today)}")
        self.lbl_week.config(text=f"This week: {fmt_dur(week)}  — Goal: {goal_h:g} h  ({pct}%)")
        self.lbl_month.config(text=f"This month: {fmt_dur(month)}")

        if HAS_MPL:
            # Plot 1: Weekly goal progress (bar)
            self.ax1.clear()
            self.ax1.set_title("Weekly Goal Progress")
            self.ax1.bar(["Studied","Goal"], [week/3600, goal_h])
            self.ax1.set_ylabel("Hours")
            self.canvas1.draw()

            # Plot 2: By subject (current week)
            self.ax2.clear()
            self.ax2.set_title("This Week by Subject")
            labels = list(sub_secs.keys())
            vals = [v/3600 for v in sub_secs.values()]
            if labels:
                self.ax2.bar(labels, vals)
                self.ax2.set_ylabel("Hours")
                self.ax2.tick_params(axis='x', rotation=20)
            self.canvas2.draw()


class App(ttk.Frame):
    def __init__(self, root):
        super().__init__(root, style="BG.TFrame")
        self.root = root
        self.pack(fill="both", expand=True)

        self.timer_job = None
        self.current_session = None  # row tuple
        self.elapsed_display = 0

        self.build_ui()
        self.refresh_subject_selectors()
        self.refresh_sessions()
        self.load_running_or_paused()

    def build_ui(self):
        # Header
        header = ttk.Frame(self, style="BG.TFrame")
        header.pack(fill="x", padx=12, pady=(12,8))

        title = ttk.Label(header, text="Study Clock Pro", font=("Segoe UI Semibold", 16))
        title.pack(side="left")

        ttk.Button(header, text="Subjects", command=self.open_subjects).pack(side="right", padx=6)
        ttk.Button(header, text="Dashboard", command=self.open_dashboard).pack(side="right", padx=6)

        # Work panel (card)
        work = ttk.Frame(self, style="Card.TFrame", padding=12)
        work.pack(fill="x", padx=12, pady=(0,12))

        # Subject/Chapter selectors
        row1 = ttk.Frame(work, style="Card.TFrame")
        row1.pack(fill="x")
        ttk.Label(row1, text="Subject:", style="Inv.TLabel").pack(side="left")
        self.subject_var = tk.StringVar()
        self.subject_map = {}  # name -> id
        self.cmb_subject = ttk.Combobox(row1, textvariable=self.subject_var, state="readonly", width=28)
        self.cmb_subject.pack(side="left", padx=8)
        self.cmb_subject.bind("<<ComboboxSelected>>", self.on_subject_change)

        ttk.Label(row1, text="Chapter:", style="Inv.TLabel").pack(side="left", padx=(16,0))
        self.chapter_var = tk.StringVar()
        self.chapter_map = {}
        self.cmb_chapter = ttk.Combobox(row1, textvariable=self.chapter_var, state="readonly", width=28)
        self.cmb_chapter.pack(side="left", padx=8)

        # Timer & controls
        row2 = ttk.Frame(work, style="Card.TFrame")
        row2.pack(fill="x", pady=(10,0))
        self.lbl_timer = ttk.Label(row2, text="00:00:00", style="Inv.TLabel", font=("Consolas", 24, "bold"))
        self.lbl_timer.pack(side="left")

        ttk.Button(row2, text="Start", style="Accent.TButton", command=self.start_clicked).pack(side="left", padx=6)
        self.btn_pause = ttk.Button(row2, text="Pause", command=self.pause_clicked, state="disabled")
        self.btn_pause.pack(side="left", padx=6)
        self.btn_resume = ttk.Button(row2, text="Resume", command=self.resume_clicked, state="disabled")
        self.btn_resume.pack(side="left", padx=6)
        self.btn_finish = ttk.Button(row2, text="Finish & Save", command=self.finish_clicked, state="disabled")
        self.btn_finish.pack(side="left", padx=6)

        # Notes
        notes_card = ttk.Frame(self, style="Card.TFrame", padding=12)
        notes_card.pack(fill="both", expand=False, padx=12, pady=(0,12))
        ttk.Label(notes_card, text="Notes", style="Inv.TLabel").pack(anchor="w")
        self.txt_notes = tk.Text(notes_card, height=5, bg=SURF, fg=FG, insertbackground=FG, relief="flat", wrap="word")
        self.txt_notes.pack(fill="both", expand=True, pady=(6,0))

        # Sessions list
        list_card = ttk.Frame(self, style="Card.TFrame", padding=12)
        list_card.pack(fill="both", expand=True, padx=12, pady=(0,12))
        head = ttk.Frame(list_card, style="Card.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text="Recent Sessions", style="Inv.TLabel").pack(side="left")
        ttk.Button(head, text="Export CSV", command=self.export_csv).pack(side="right")

        cols = ("id","created","status","duration","subject","chapter")
        self.tree = ttk.Treeview(list_card, columns=cols, show="headings", selectmode="browse")
        for c in cols:
            self.tree.heading(c, text=c.capitalize())
        self.tree.column("id", width=60, anchor="center")
        self.tree.column("created", width=150, anchor="w")
        self.tree.column("status", width=90, anchor="center")
        self.tree.column("duration", width=90, anchor="center")
        self.tree.column("subject", width=180, anchor="w")
        self.tree.column("chapter", width=180, anchor="w")
        self.tree.pack(fill="both", expand=True, pady=(6,0))

    def refresh_subject_selectors(self):
        subs = list_subjects()
        names = [s[1] for s in subs]
        self.subject_map = {s[1]: s[0] for s in subs}
        self.cmb_subject["values"] = names
        if names and not self.subject_var.get():
            self.subject_var.set(names[0])
            self.populate_chapters_for_selected_subject()

    def on_subject_change(self, evt=None):
        self.populate_chapters_for_selected_subject()

    def populate_chapters_for_selected_subject(self):
        self.chapter_var.set("")
        name = self.subject_var.get()
        if not name:
            self.cmb_chapter["values"] = []
            return
        sid = self.subject_map.get(name)
        chaps = list_chapters(sid)
        names = [c[1] for c in chaps]
        self.chapter_map = {c[1]: c[0] for c in chaps}
        self.cmb_chapter["values"] = names
        if names:
            self.chapter_var.set(names[0])

    def open_subjects(self):
        SubjectManager(self.root, refresh_callback=self.refresh_subject_selectors)

    def open_dashboard(self):
        Dashboard(self.root)

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            title="Export sessions as CSV",
            defaultextension=".csv", filetypes=[("CSV files","*.csv")]
        )
        if not path: return
        export_all_csv(path)
        messagebox.showinfo("Exported", f"Saved to:\n{path}")

    def refresh_sessions(self):
        for r in self.tree.get_children():
            self.tree.delete(r)
        rows = list_recent_sessions()
        now = time.time()
        for sid, created, status, acc, last, end_ts, subj, chap in rows:
            dur = acc + (seconds_between(last, now) if status == "running" and last else 0)
            self.tree.insert("", "end", values=(sid, created, status, fmt_dur(dur), subj or "", chap or ""))

    def load_running_or_paused(self):
        run = get_running_session()
        if run:
            self.current_session = run
            self.start_timer_display()
            self.set_control_state("running")
            return
        paused = get_paused_latest()
        if paused:
            self.current_session = paused
            acc = paused[5] or 0
            self.lbl_timer.config(text=fmt_dur(acc))
            self.set_control_state("paused")
        else:
            self.set_control_state("idle")

    def resolve_selected_subject_chapter(self):
        subject_name = self.subject_var.get().strip()
        chapter_name = self.chapter_var.get().strip()
        sid = self.subject_map.get(subject_name)
        cid = self.chapter_map.get(chapter_name) if subject_name else None
        return sid, cid

    def start_clicked(self):
        # if a paused session exists, resume that
        if self.current_session and self.current_session[4] == "paused":
            self.resume_clicked()
            return

        sid, cid = self.resolve_selected_subject_chapter()
        notes = self.txt_notes.get("1.0", "end").strip()
        session_id = start_new_session(sid, cid, notes)
        run = get_running_session()
        self.current_session = run
        self.start_timer_display()
        self.set_control_state("running")
        self.refresh_sessions()

    def pause_clicked(self):
        if not self.current_session: return
        sid = self.current_session[0]
        # compute new accum
        _,_, last_start_ts,_, status, accum_sec, *_ = self.current_session
        if status != "running":
            return
        now = time.time()
        gained = seconds_between(last_start_ts, now)
        new_accum = (accum_sec or 0) + gained
        update_session_fields(sid, status='paused', accum_sec=new_accum, last_start_ts=None)
        # reload
        self.current_session = get_paused_latest()
        self.stop_timer_display()
        self.lbl_timer.config(text=fmt_dur(new_accum))
        self.set_control_state("paused")
        self.refresh_sessions()

    def resume_clicked(self):
        if not self.current_session:  # try paused latest
            self.current_session = get_paused_latest()
        if not self.current_session: return
        sid = self.current_session[0]
        update_session_fields(sid, status='running', last_start_ts=time.time())
        self.current_session = get_running_session()
        self.start_timer_display()
        self.set_control_state("running")
        self.refresh_sessions()

    def finish_clicked(self):
        if not self.current_session: return
        sid = self.current_session[0]
        _,_, last_start_ts,_, status, accum_sec, *_ = self.current_session
        now = time.time()
        add = 0
        if status == "running" and last_start_ts:
            add = seconds_between(last_start_ts, now)
        total = (accum_sec or 0) + add

        # update subject/chapter/notes from current selectors
        subj_id, chap_id = self.resolve_selected_subject_chapter()
        notes = self.txt_notes.get("1.0", "end").strip()

        update_session_fields(sid, status='completed', end_ts=now, accum_sec=total,
                              last_start_ts=None, subject_id=subj_id, chapter_id=chap_id, notes=notes)
        self.stop_timer_display()
        self.lbl_timer.config(text="00:00:00")
        self.current_session = None
        self.set_control_state("idle")
        self.refresh_sessions()
        messagebox.showinfo("Saved", f"Session saved — {fmt_dur(total)}")

    def set_control_state(self, state):
        # idle | running | paused
        if state == "idle":
            self.btn_pause.config(state="disabled")
            self.btn_resume.config(state="disabled")
            self.btn_finish.config(state="disabled")
        elif state == "running":
            self.btn_pause.config(state="normal")
            self.btn_resume.config(state="disabled")
            self.btn_finish.config(state="normal")
        elif state == "paused":
            self.btn_pause.config(state="disabled")
            self.btn_resume.config(state="normal")
            self.btn_finish.config(state="normal")

    def start_timer_display(self):
        self.stop_timer_display()
        self.tick()

    def stop_timer_display(self):
        if self.timer_job:
            self.after_cancel(self.timer_job)
            self.timer_job = None

    def tick(self):
        if not self.current_session: return
        _, _, last_start_ts, _, status, accum_sec, *_ = self.current_session
        if status != "running":
            return
        now = time.time()
        val = (accum_sec or 0) + seconds_between(last_start_ts, now)
        self.lbl_timer.config(text=fmt_dur(val))
        self.timer_job = self.after(250, self.tick)

#### ---------- MAIN ----------
def main():
    init_db()
    root = tk.Tk()
    root.title("Study Clock Pro")
    root.minsize(900, 640)
    try:
        root.call("tk", "scaling", 1.25)  # nice size on Windows
    except Exception:
        pass
    apply_theme(root)
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
