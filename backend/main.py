import asyncio
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="CodeSync")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "codesync.db")
# Code is compiled and run in RUN_DIR; PCH_DIR holds the precompiled <bits/stdc++.h>.
# These must stay OUTSIDE the backend folder: uvicorn --reload watches *.py files, and every
# Python run writes a main.py, which would restart the server and wipe all rooms.
# Both can be moved with environment variables if needed.
WORK_ROOT = os.path.join(tempfile.gettempdir(), "codesync")
RUN_DIR = os.environ.get("CODESYNC_RUN_DIR", os.path.join(WORK_ROOT, "runs"))
PCH_DIR = os.environ.get("CODESYNC_PCH_DIR", os.path.join(WORK_ROOT, "pch"))
os.makedirs(RUN_DIR, exist_ok=True)
os.makedirs(PCH_DIR, exist_ok=True)

# ---------------------------------------------------------------- problems
def lc(slug: str) -> str:
    return f"https://leetcode.com/problems/{slug}/"


PROBLEMS = [
    {
        "id": 1, "title": "Two Sum", "difficulty": "Easy", "url": lc("two-sum"),
        "statement": (
            "Given n integers and a target, print the indices (0-based, ascending) "
            "of two numbers that add up to the target.\n\n"
            "Input:\nline 1: n and target\nline 2: n integers\n\n"
            "Example:\n4 9\n2 7 11 15\nOutput: 0 1"
        ),
    },
    {
        "id": 2, "title": "Valid Palindrome", "difficulty": "Easy", "url": lc("valid-palindrome"),
        "statement": (
            "Given a string, print YES if it reads the same forwards and backwards "
            "(ignore case and non-alphanumeric characters), otherwise NO.\n\n"
            "Example:\nA man, a plan, a canal: Panama\nOutput: YES"
        ),
    },
    {
        "id": 3, "title": "Binary Search", "difficulty": "Easy", "url": lc("binary-search"),
        "statement": (
            "Given a sorted array and a target, print the index of the target, "
            "or -1 if it is not present. Aim for O(log n).\n\n"
            "Input:\nline 1: n and target\nline 2: n sorted integers\n\n"
            "Example:\n5 7\n1 3 5 7 9\nOutput: 3"
        ),
    },
    {
        "id": 4, "title": "Valid Parentheses", "difficulty": "Easy", "url": lc("valid-parentheses"),
        "statement": (
            "Given a string made only of the characters ()[]{}, print YES if every "
            "bracket is closed by the same type in the correct order, otherwise NO.\n\n"
            "Examples:\n()[]{}  ->  YES\n(]  ->  NO"
        ),
    },
    {
        "id": 5, "title": "Best Time to Buy and Sell Stock", "difficulty": "Easy",
        "url": lc("best-time-to-buy-and-sell-stock"),
        "statement": (
            "Given n daily prices, buy on one day and sell on a later day. "
            "Print the maximum profit (0 if no profit is possible).\n\n"
            "Input:\nline 1: n\nline 2: n prices\n\n"
            "Example:\n6\n7 1 5 3 6 4\nOutput: 5"
        ),
    },
    {
        "id": 6, "title": "Climbing Stairs", "difficulty": "Easy", "url": lc("climbing-stairs"),
        "statement": (
            "You can climb 1 or 2 steps at a time. Print the number of distinct "
            "ways to reach step n.\n\nExample:\n5\nOutput: 8"
        ),
    },
    {
        "id": 7, "title": "Maximum Subarray", "difficulty": "Medium", "url": lc("maximum-subarray"),
        "statement": (
            "Given n integers, print the largest sum of any non-empty contiguous subarray.\n\n"
            "Input:\nline 1: n\nline 2: n integers\n\n"
            "Example:\n9\n-2 1 -3 4 -1 2 1 -5 4\nOutput: 6"
        ),
    },
    {
        "id": 8, "title": "Longest Substring Without Repeating Characters", "difficulty": "Medium",
        "url": lc("longest-substring-without-repeating-characters"),
        "statement": (
            "Given a string, print the length of the longest substring "
            "without repeating characters.\n\nExample:\nabcabcbb\nOutput: 3"
        ),
    },
    {
        "id": 9, "title": "Container With Most Water", "difficulty": "Medium",
        "url": lc("container-with-most-water"),
        "statement": (
            "Given n vertical line heights, pick two lines that together with the x-axis "
            "hold the most water. Print that maximum area.\n\n"
            "Input:\nline 1: n\nline 2: n heights\n\n"
            "Example:\n9\n1 8 6 2 5 4 8 3 7\nOutput: 49"
        ),
    },
    {
        "id": 10, "title": "Product of Array Except Self", "difficulty": "Medium",
        "url": lc("product-of-array-except-self"),
        "statement": (
            "Given n integers, print n numbers where the i-th is the product of all "
            "elements except the i-th. Do it without division.\n\n"
            "Input:\nline 1: n\nline 2: n integers\n\n"
            "Example:\n4\n1 2 3 4\nOutput: 24 12 8 6"
        ),
    },
    {
        "id": 11, "title": "Merge Intervals", "difficulty": "Medium", "url": lc("merge-intervals"),
        "statement": (
            "Given n intervals, merge all overlapping ones and print the result "
            "sorted by start, one interval per line.\n\n"
            "Input:\nline 1: n\nnext n lines: start end\n\n"
            "Example:\n4\n1 3\n2 6\n8 10\n15 18\nOutput:\n1 6\n8 10\n15 18"
        ),
    },
    {
        "id": 12, "title": "Coin Change", "difficulty": "Medium", "url": lc("coin-change"),
        "statement": (
            "Given n coin values (unlimited supply of each) and an amount, print the "
            "fewest coins needed to make the amount, or -1 if impossible.\n\n"
            "Input:\nline 1: n and amount\nline 2: n coin values\n\n"
            "Example:\n3 11\n1 2 5\nOutput: 3"
        ),
    },
]
PROBLEMS_BY_ID = {p["id"]: p for p in PROBLEMS}
MAX_CUSTOM_PROBLEMS = 30

STARTERS = {
    "python": "# Write your solution here\n",
    "cpp": "#include <bits/stdc++.h>\nusing namespace std;\n\nint main() {\n    \n    return 0;\n}\n",
    "c": "#include <stdio.h>\n\nint main(void) {\n    \n    return 0;\n}\n",
    "java": (
        "import java.util.*;\n\npublic class Main {\n"
        "    public static void main(String[] args) {\n"
        "        Scanner sc = new Scanner(System.in);\n        \n    }\n}\n"
    ),
    "javascript": "// Read all input with: const input = require('fs').readFileSync(0, 'utf8');\n",
}

# To add a language: add an entry here, a starter above, and a branch in execute().
# "needs" lists the programs that must be installed on the server for it to be offered.
LANGUAGES = {
    "python": {"label": "Python", "monaco": "python", "needs": []},
    "cpp": {"label": "C++", "monaco": "cpp", "needs": ["g++"]},
    "c": {"label": "C", "monaco": "c", "needs": ["gcc"]},
    "java": {"label": "Java", "monaco": "java", "needs": ["javac", "java"]},
    "javascript": {"label": "JavaScript", "monaco": "javascript", "needs": ["node"]},
}


def language_available(lang: str) -> bool:
    info = LANGUAGES.get(lang)
    return bool(info) and all(shutil.which(tool) for tool in info["needs"])


def available_languages() -> list:
    return [
        {"id": key, "label": info["label"], "monaco": info["monaco"]}
        for key, info in LANGUAGES.items()
        if language_available(key)
    ]

DEFAULT_MINUTES = 30
MAX_OUTPUT = 4000
COMPILE_TIMEOUT = 120   # seconds (the first C++ compile on Windows can be slow)
RUN_TIMEOUT = 10        # seconds for the program itself
CXX_FLAGS = ["-O1", "-std=gnu++17", "-pipe"]

# ---------------------------------------------------------------- database
def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    with db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                room_id TEXT PRIMARY KEY,
                candidate TEXT,
                problem_title TEXT,
                language TEXT,
                code TEXT,
                output TEXT,
                problem_solving INTEGER,
                code_quality INTEGER,
                communication INTEGER,
                comments TEXT,
                created_at REAL
            )"""
        )


init_db()

# ---------------------------------------------------------------- rooms
rooms: dict = {}


def create_room(minutes: int) -> dict:
    room_id = secrets.token_urlsafe(6)
    room = {
        "id": room_id,
        "host_token": secrets.token_urlsafe(16),
        "code": STARTERS["python"],
        "language": "python",
        "problem_id": None,
        "custom_problems": [],
        "interviewer_edit": False,  # interviewers are view-only unless they switch this on
        "duration": minutes * 60,
        "started_at": None,
        "locked": False,
        "output": None,
        "running": False,
        "candidate_name": None,
        "labels": {},  # "role:name" -> "Interviewer 1" / "Candidate"
        "counts": {"interviewer": 0, "candidate": 0},
        "clients": {},  # websocket -> {"name", "role"}
        "timer_task": None,
    }
    rooms[room_id] = room
    return room


def get_problem(room: dict, problem_id):
    if problem_id in PROBLEMS_BY_ID:
        return PROBLEMS_BY_ID[problem_id]
    for p in room["custom_problems"]:
        if p["id"] == problem_id:
            return p
    return None


def assign_label(room: dict, role: str, name: str) -> str:
    """Interviewer 1, Interviewer 2, ... and Candidate. The same person keeps their label if they rejoin."""
    key = f"{role}:{name}"
    if key in room["labels"]:
        return room["labels"][key]
    room["counts"][role] += 1
    n = room["counts"][role]
    if role == "candidate":
        label = "Candidate" if n == 1 else f"Candidate {n}"
    else:
        label = f"Interviewer {n}"
    room["labels"][key] = label
    return label


def refresh_lock(room: dict):
    if (
        room["started_at"]
        and not room["locked"]
        and time.time() >= room["started_at"] + room["duration"]
    ):
        room["locked"] = True


def state_msg(room: dict) -> dict:
    refresh_lock(room)
    remaining = room["duration"]
    if room["started_at"]:
        remaining = max(0.0, room["duration"] - (time.time() - room["started_at"]))
    return {
        "type": "state",
        "room_id": room["id"],
        "code": room["code"],
        "language": room["language"],
        "problem": get_problem(room, room["problem_id"]),
        "custom_problems": [
            {"id": p["id"], "title": p["title"], "difficulty": p["difficulty"]}
            for p in room["custom_problems"]
        ],
        "interviewer_edit": room["interviewer_edit"],
        "duration": room["duration"],
        "started": room["started_at"] is not None,
        "remaining": round(remaining, 1),
        "locked": room["locked"],
        "output": room["output"],
        "users": [
            {"name": c["name"], "role": c["role"], "label": c["label"]}
            for c in room["clients"].values()
        ],
    }


async def broadcast(room: dict, payload: dict, exclude=None):
    dead = []
    for client in list(room["clients"]):
        if client is exclude:
            continue
        try:
            await client.send_json(payload)
        except Exception:
            dead.append(client)
    for client in dead:
        room["clients"].pop(client, None)


async def lock_when_done(room: dict, delay: float):
    await asyncio.sleep(delay)
    if not room["locked"]:
        room["locked"] = True
        await broadcast(room, state_msg(room))


# ---------------------------------------------------------------- code runner
def _clip(text: str) -> str:
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + "\n...[output truncated]"


_pch = {"ready": False}


def _cxx_env(gpp: str) -> dict:
    env = os.environ.copy()
    # Make sure the compiler's own folder (and its DLL files) is on PATH.
    env["PATH"] = os.path.dirname(gpp) + os.pathsep + env.get("PATH", "")
    return env


def _build_pch(gpp: str):
    """Precompile <bits/stdc++.h> once, so every later C++ run compiles much faster."""
    env = _cxx_env(gpp)
    inc_dir = os.path.join(PCH_DIR, "bits")
    os.makedirs(inc_dir, exist_ok=True)
    probe = subprocess.run(
        [gpp, "-x", "c++", "-std=gnu++17", "-M", "-"],
        input="#include <bits/stdc++.h>\n", capture_output=True, text=True,
        timeout=120, env=env,
    )
    header = None
    for tok in probe.stdout.replace("\\\n", " ").split():
        if tok.replace("\\", "/").endswith("bits/stdc++.h"):
            header = tok
            break
    if not header or not os.path.exists(header):
        return
    local_header = os.path.join(inc_dir, "stdc++.h")
    shutil.copyfile(header, local_header)
    gch_tmp = os.path.join(inc_dir, "stdc++.h.gch.tmp")
    gch = os.path.join(inc_dir, "stdc++.h.gch")
    built = subprocess.run(
        [gpp, *CXX_FLAGS, "-x", "c++-header", local_header, "-o", gch_tmp],
        capture_output=True, text=True, timeout=600, env=env,
    )
    if built.returncode == 0 and os.path.exists(gch_tmp):
        os.replace(gch_tmp, gch)
        _pch["ready"] = True


def _run_compiler(cmd: list, folder: str, env: dict):
    """Runs a compiler. Returns (error_result_or_None, compile_ms)."""
    started = time.time()
    try:
        comp = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=COMPILE_TIMEOUT, cwd=folder, env=env, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "stdout": "",
            "stderr": (
                f"Compilation took longer than {COMPILE_TIMEOUT}s (this is the compiler, "
                "not your program)."
            ),
        }, None
    ms = int((time.time() - started) * 1000)
    if comp.returncode != 0:
        msg = (comp.stderr or "") + (comp.stdout or "")
        if not msg.strip():
            msg = (
                f"Compiler exited with code {comp.returncode} but printed no message.\n"
                f"Compiler used: {cmd[0]}"
            )
            if comp.returncode in (3221225781, -1073741515):
                msg += (
                    "\nThis usually means the compiler cannot find its DLL files. "
                    "Make sure C:\\msys64\\ucrt64\\bin is first in your PATH."
                )
        return {
            "status": "compile_error", "stdout": "", "stderr": _clip(msg), "compile_ms": ms,
        }, ms
    return None, ms


def _missing(tool: str) -> dict:
    return {"status": "error", "stdout": "", "stderr": f"{tool} is not installed on the server"}


def execute(language: str, code: str, stdin_text: str = "", timeout: int = RUN_TIMEOUT) -> dict:
    if language not in LANGUAGES:
        return {"status": "error", "stdout": "", "stderr": "Unsupported language"}
    with tempfile.TemporaryDirectory(dir=RUN_DIR, ignore_cleanup_errors=True) as folder:
        try:
            env = os.environ.copy()
            compile_ms = None
            exe = os.path.join(folder, "main.exe" if os.name == "nt" else "main")

            def write(name: str) -> str:
                path = os.path.join(folder, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(code)
                return path

            if language == "python":
                cmd = [sys.executable, write("main.py")]

            elif language == "javascript":
                node = shutil.which("node")
                if not node:
                    return _missing("Node.js")
                cmd = [node, write("main.js")]

            elif language in ("cpp", "c"):
                compiler = shutil.which("g++" if language == "cpp" else "gcc")
                if not compiler:
                    return _missing("g++" if language == "cpp" else "gcc")
                env = _cxx_env(compiler)
                src = write("main.cpp" if language == "cpp" else "main.c")
                if language == "cpp":
                    flags = list(CXX_FLAGS)
                    if _pch["ready"]:
                        flags += ["-I", PCH_DIR]
                    compile_cmd = [compiler, *flags, "-o", exe, src]
                else:
                    compile_cmd = [compiler, "-O1", "-std=gnu11", "-pipe", "-o", exe, src, "-lm"]
                err, compile_ms = _run_compiler(compile_cmd, folder, env)
                if err:
                    return err
                cmd = [exe]

            elif language == "java":
                javac, java = shutil.which("javac"), shutil.which("java")
                if not javac or not java:
                    return _missing("Java (JDK)")
                # The file must be named after the public class (Main by default).
                m = re.search(r"public\s+(?:(?:final|abstract)\s+)*class\s+(\w+)", code)
                cls = m.group(1) if m else "Main"
                src = write(f"{cls}.java")
                err, compile_ms = _run_compiler(
                    [javac, "-encoding", "UTF-8", "-d", folder, src], folder, env
                )
                if err:
                    return err
                cmd = [java, "-Xmx256m", "-XX:+UseSerialGC", "-cp", folder, cls]

            started = time.time()
            run = subprocess.run(
                cmd, input=stdin_text, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
                cwd=folder, env=env,
            )
            result = {
                "status": "ok" if run.returncode == 0 else "runtime_error",
                "stdout": _clip(run.stdout),
                "stderr": _clip(run.stderr),
                "time_ms": int((time.time() - started) * 1000),
            }
            if language == "java" and "Could not find or load main class" in run.stderr:
                result["stderr"] += "\nTip: the public class must be named Main (or match your file's class)."
            if compile_ms is not None:
                result["compile_ms"] = compile_ms
            return result
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "stdout": "",
                "stderr": f"Time limit exceeded ({timeout}s)",
            }
        except FileNotFoundError:
            return {"status": "error", "stdout": "", "stderr": "A required program was not found on the server"}
        except OSError as e:
            return {"status": "error", "stdout": "", "stderr": f"Could not run the program: {e}"}


def _warm_up():
    """Runs once in the background at startup: builds the C++ header cache and warms up Python/g++."""
    try:
        gpp = shutil.which("g++")
        if gpp:
            _build_pch(gpp)
            execute("cpp", "#include <iostream>\nint main(){std::cout<<1;}", "", 60)
        execute("python", "print(1)", "", 60)
    except Exception:
        traceback.print_exc()


# ---------------------------------------------------------------- REST API
class CreateRoomBody(BaseModel):
    duration_minutes: int = Field(default=DEFAULT_MINUTES, ge=1, le=180)


class ScoreBody(BaseModel):
    token: str
    problem_solving: int = Field(ge=1, le=5)
    code_quality: int = Field(ge=1, le=5)
    communication: int = Field(ge=1, le=5)
    comments: str = ""


@app.get("/")
def health():
    return {"status": "CodeSync running", "cpp_fast_header_ready": _pch["ready"]}


@app.get("/languages")
def list_languages():
    """Only languages whose compiler/runtime is installed on the server are offered."""
    return available_languages()


@app.get("/problems")
def list_problems():
    return [
        {"id": p["id"], "title": p["title"], "difficulty": p["difficulty"]}
        for p in PROBLEMS
    ]


CF_URL = "https://codeforces.com/api/problemset.problems"
CF_TTL = 3600  # refresh the cached list once an hour
_cf = {"at": 0.0, "problems": [], "tags": []}
_cf_lock = threading.Lock()


def _difficulty_from_rating(rating):
    if rating is None:
        return "Medium"
    if rating <= 1200:
        return "Easy"
    if rating <= 1900:
        return "Medium"
    return "Hard"


def _load_codeforces():
    with _cf_lock:
        if _cf["problems"] and time.time() - _cf["at"] < CF_TTL:
            return
        req = urllib.request.Request(
            CF_URL, headers={"User-Agent": "CodeSync/1.0 (interview platform)"}
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.load(resp)
        if data.get("status") != "OK":
            raise RuntimeError("Codeforces API returned an error")
        stats = {}
        for st in data["result"].get("problemStatistics", []):
            if "contestId" in st and "index" in st:
                stats[(st["contestId"], st["index"])] = st.get("solvedCount", 0)
        problems, tags = [], set()
        for p in data["result"].get("problems", []):
            if "contestId" not in p or "index" not in p or "name" not in p:
                continue
            rating = p.get("rating")
            ptags = p.get("tags", [])
            tags.update(ptags)
            problems.append(
                {
                    "key": f"cf-{p['contestId']}-{p['index']}",
                    "code": f"{p['contestId']}{p['index']}",
                    "name": p["name"],
                    "rating": rating,
                    "difficulty": _difficulty_from_rating(rating),
                    "tags": ptags,
                    "solved": stats.get((p["contestId"], p["index"]), 0),
                    "url": f"https://codeforces.com/problemset/problem/{p['contestId']}/{p['index']}",
                }
            )
        problems.sort(key=lambda x: -x["solved"])
        _cf.update(at=time.time(), problems=problems, tags=sorted(tags))


@app.get("/online/problems")
def online_problems(q: str = "", difficulty: str = "", tag: str = "", limit: int = 30):
    """Browse thousands of real Codeforces problems. Filters: name/id, difficulty, topic."""
    try:
        _load_codeforces()
    except Exception:
        if not _cf["problems"]:
            raise HTTPException(
                503, "Could not reach Codeforces right now. Check your internet connection and try again."
            )
    items = _cf["problems"]
    query = q.strip().lower()
    if query:
        items = [p for p in items if query in p["name"].lower() or query == p["code"].lower()]
    if difficulty in ("Easy", "Medium", "Hard"):
        items = [p for p in items if p["difficulty"] == difficulty and p["rating"] is not None]
    if tag:
        items = [p for p in items if tag in p["tags"]]
    limit = max(1, min(limit, 100))
    return {"total": len(items), "problems": items[:limit], "tags": _cf["tags"]}


@app.post("/rooms")
def make_room(body: CreateRoomBody = CreateRoomBody()):
    room = create_room(body.duration_minutes)
    return {"room_id": room["id"], "host_token": room["host_token"]}


@app.get("/rooms/{room_id}")
def room_exists(room_id: str):
    room = rooms.get(room_id)
    if not room:
        raise HTTPException(404, "Room not found")
    return {"room_id": room_id, "started": room["started_at"] is not None, "locked": room["locked"]}


@app.post("/rooms/{room_id}/score")
def submit_score(room_id: str, body: ScoreBody):
    room = rooms.get(room_id)
    if not room:
        raise HTTPException(404, "Room not found")
    if body.token != room["host_token"]:
        raise HTTPException(403, "Only an interviewer can submit a score")
    problem = get_problem(room, room["problem_id"])
    output = room["output"]["stdout"] if room["output"] else ""
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                room_id,
                room["candidate_name"] or "Candidate",
                problem["title"] if problem else "No problem selected",
                room["language"],
                room["code"],
                output,
                body.problem_solving,
                body.code_quality,
                body.communication,
                body.comments,
                time.time(),
            ),
        )
    return {"saved": True}


@app.get("/sessions/{room_id}")
def get_session(room_id: str):
    with db() as conn:
        row = conn.execute(
            "SELECT candidate, problem_title, language, code, output, problem_solving, "
            "code_quality, communication, comments, created_at FROM sessions WHERE room_id=?",
            (room_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    keys = [
        "candidate", "problem_title", "language", "code", "output",
        "problem_solving", "code_quality", "communication", "comments", "created_at",
    ]
    data = dict(zip(keys, row))
    data["room_id"] = room_id
    data["total"] = data["problem_solving"] + data["code_quality"] + data["communication"]
    return data


# ---------------------------------------------------------------- WebSocket
async def handle(room: dict, ws: WebSocket, info: dict, msg: dict):
    kind = msg.get("type")
    role = info["role"]
    refresh_lock(room)

    if kind == "code":
        if room["locked"]:
            await ws.send_json(state_msg(room))  # revert the sender's editor
            return
        if role == "interviewer" and not room["interviewer_edit"]:
            # Interviewers are view-only by default: ignore the edit and restore their editor.
            await ws.send_json({"type": "code", "code": room["code"]})
            return
        room["code"] = str(msg.get("code", ""))[:50000]
        await broadcast(
            room,
            {
                "type": "code",
                "code": room["code"],
                "by": {"name": info["name"], "role": role, "label": info["label"]},
            },
            exclude=ws,
        )

    elif kind == "language":
        lang = msg.get("language")
        if room["locked"] or lang not in LANGUAGES:
            return
        if not language_available(lang):
            await ws.send_json(
                {"type": "error", "message": f"{LANGUAGES[lang]['label']} is not installed on the server"}
            )
            return
        old_starter = STARTERS.get(room["language"])
        room["language"] = lang
        if room["code"].strip() in ("", (old_starter or "").strip()):
            room["code"] = STARTERS[lang]
        await broadcast(room, state_msg(room))

    elif kind == "set_interviewer_edit":
        if role != "interviewer":
            return
        room["interviewer_edit"] = bool(msg.get("enabled"))
        await broadcast(room, state_msg(room))

    elif kind == "select_problem":
        if role != "interviewer" or room["started_at"]:
            return
        if get_problem(room, msg.get("problem_id")):
            room["problem_id"] = msg["problem_id"]
            await broadcast(room, state_msg(room))

    elif kind == "add_problem":
        if role != "interviewer" or room["started_at"]:
            return
        title = str(msg.get("title", "")).strip()[:120]
        statement = str(msg.get("statement", "")).strip()[:6000]
        difficulty = msg.get("difficulty")
        if difficulty not in ("Easy", "Medium", "Hard"):
            difficulty = "Medium"
        url = str(msg.get("url", "")).strip()[:300]
        if not url.startswith(("http://", "https://")):
            url = ""
        if title and not statement and url:
            statement = (
                "Open the original problem using the link above to read the full statement. "
                "Read the input from stdin and print the answer to stdout."
            )
        if not title or not statement:
            await ws.send_json({"type": "error", "message": "Add a title and either the statement or a link"})
            return
        if len(room["custom_problems"]) >= MAX_CUSTOM_PROBLEMS:
            await ws.send_json({"type": "error", "message": "Too many custom problems in this room"})
            return
        problem = {
            "id": 1000 + len(room["custom_problems"]) + 1,
            "title": title,
            "difficulty": difficulty,
            "statement": statement,
            "url": url,
        }
        room["custom_problems"].append(problem)
        room["problem_id"] = problem["id"]
        await broadcast(room, state_msg(room))

    elif kind == "start":
        if role != "interviewer" or room["started_at"]:
            return
        if room["problem_id"] is None:
            await ws.send_json({"type": "error", "message": "Select a problem first"})
            return
        room["started_at"] = time.time()
        room["timer_task"] = asyncio.create_task(lock_when_done(room, room["duration"]))
        await broadcast(room, state_msg(room))

    elif kind == "end":
        if role != "interviewer":
            return
        room["locked"] = True
        if room["timer_task"]:
            room["timer_task"].cancel()
        await broadcast(room, state_msg(room))

    elif kind == "run":
        if room["running"] or (room["locked"] and role != "interviewer"):
            return
        room["running"] = True
        await broadcast(room, {"type": "running"})
        try:
            result = await asyncio.to_thread(
                execute, room["language"], room["code"], str(msg.get("stdin", ""))
            )
        finally:
            room["running"] = False
        result["ran_by"] = info["name"]
        room["output"] = result
        await broadcast(room, {"type": "output", "output": result})


@app.websocket("/ws/{room_id}")
async def ws_endpoint(ws: WebSocket, room_id: str, name: str = "Guest", token: str = ""):
    room = rooms.get(room_id)
    if not room:
        await ws.close(code=4404)
        return
    await ws.accept()
    # Anyone who joins with the interviewer token is an interviewer (there can be several).
    role = "interviewer" if token and token == room["host_token"] else "candidate"
    person = name[:30] or "Guest"
    info = {"name": person, "role": role, "label": assign_label(room, role, person)}
    room["clients"][ws] = info
    if role == "candidate":
        room["candidate_name"] = info["name"]
    await ws.send_json({"type": "welcome", "role": role, "label": info["label"]})
    await broadcast(room, state_msg(room))
    try:
        while True:
            msg = await ws.receive_json()
            await handle(room, ws, info, msg)
    except WebSocketDisconnect:
        pass
    except Exception:
        traceback.print_exc()
    finally:
        room["clients"].pop(ws, None)
        await broadcast(room, state_msg(room))


threading.Thread(target=_warm_up, daemon=True).start()
