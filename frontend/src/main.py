import asyncio
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback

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

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "codesync.db")

# ---------------------------------------------------------------- problems
PROBLEMS = [
    {
        "id": 1,
        "title": "Two Sum",
        "difficulty": "Easy",
        "statement": (
            "Given n integers and a target, print the indices (0-based, ascending) "
            "of two numbers that add up to the target.\n\n"
            "Input:\nline 1: n and target\nline 2: n integers\n\n"
            "Example:\n4 9\n2 7 11 15\nOutput: 0 1"
        ),
    },
    {
        "id": 2,
        "title": "Valid Palindrome",
        "difficulty": "Easy",
        "statement": (
            "Given a string, print YES if it reads the same forwards and backwards "
            "(ignore case and non-alphanumeric characters), otherwise NO.\n\n"
            "Example:\nA man, a plan, a canal: Panama\nOutput: YES"
        ),
    },
    {
        "id": 3,
        "title": "Binary Search",
        "difficulty": "Easy",
        "statement": (
            "Given a sorted array and a target, print the index of the target, "
            "or -1 if it is not present. Aim for O(log n).\n\n"
            "Input:\nline 1: n and target\nline 2: n sorted integers\n\n"
            "Example:\n5 7\n1 3 5 7 9\nOutput: 3"
        ),
    },
    {
        "id": 4,
        "title": "Climbing Stairs",
        "difficulty": "Medium",
        "statement": (
            "You can climb 1 or 2 steps at a time. Print the number of distinct "
            "ways to reach step n.\n\nExample:\n5\nOutput: 8"
        ),
    },
    {
        "id": 5,
        "title": "Longest Substring Without Repeating Characters",
        "difficulty": "Medium",
        "statement": (
            "Given a string, print the length of the longest substring "
            "without repeating characters.\n\nExample:\nabcabcbb\nOutput: 3"
        ),
    },
]
PROBLEMS_BY_ID = {p["id"]: p for p in PROBLEMS}

STARTERS = {
    "python": "# Write your solution here\n",
    "cpp": "#include <bits/stdc++.h>\nusing namespace std;\n\nint main() {\n    \n    return 0;\n}\n",
}

DEFAULT_MINUTES = 30
MAX_OUTPUT = 4000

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
        "duration": minutes * 60,
        "started_at": None,
        "locked": False,
        "output": None,
        "running": False,
        "candidate_name": None,
        "clients": {},  # websocket -> {"name", "role"}
        "timer_task": None,
    }
    rooms[room_id] = room
    return room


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
        "problem": PROBLEMS_BY_ID.get(room["problem_id"]),
        "duration": room["duration"],
        "started": room["started_at"] is not None,
        "remaining": round(remaining, 1),
        "locked": room["locked"],
        "output": room["output"],
        "users": [
            {"name": c["name"], "role": c["role"]} for c in room["clients"].values()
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


def execute(language: str, code: str, stdin_text: str = "", timeout: int = 5) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        try:
            env = os.environ.copy()
            if language == "python":
                path = os.path.join(folder, "main.py")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(code)
                cmd = [sys.executable, path]
            elif language == "cpp":
                src = os.path.join(folder, "main.cpp")
                exe = os.path.join(folder, "main.exe" if os.name == "nt" else "main")
                with open(src, "w", encoding="utf-8") as f:
                    f.write(code)
                gpp = shutil.which("g++")
                if not gpp:
                    return {"status": "error", "stdout": "", "stderr": "g++ not found on server PATH"}
                # Make sure the compiler's own folder (and its DLLs) is on PATH.
                env["PATH"] = os.path.dirname(gpp) + os.pathsep + env.get("PATH", "")
                flags = ["-O2"] + (["-static"] if os.name == "nt" else [])
                comp = subprocess.run(
                    [gpp, *flags, "-o", exe, src],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=30,
                    cwd=folder, env=env, stdin=subprocess.DEVNULL,
                )
                if comp.returncode != 0:
                    msg = (comp.stderr or "") + (comp.stdout or "")
                    if not msg.strip():
                        msg = (
                            f"Compiler exited with code {comp.returncode} but printed no message.\n"
                            f"Compiler used: {gpp}"
                        )
                        if comp.returncode in (3221225781, -1073741515):
                            msg += (
                                "\nThis usually means g++ cannot find its DLL files. "
                                "Make sure C:\\msys64\\ucrt64\\bin is first in your PATH."
                            )
                    return {"status": "compile_error", "stdout": "", "stderr": _clip(msg)}
                cmd = [exe]
            else:
                return {"status": "error", "stdout": "", "stderr": "Unsupported language"}

            started = time.time()
            run = subprocess.run(
                cmd, input=stdin_text, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
                cwd=folder, env=env,
            )
            return {
                "status": "ok" if run.returncode == 0 else "runtime_error",
                "stdout": _clip(run.stdout),
                "stderr": _clip(run.stderr),
                "time_ms": int((time.time() - started) * 1000),
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "stdout": "",
                "stderr": f"Time limit exceeded ({timeout}s)",
            }
        except FileNotFoundError:
            return {"status": "error", "stdout": "", "stderr": "Compiler not found on server (g++)"}
        except OSError as e:
            return {"status": "error", "stdout": "", "stderr": f"Could not run the program: {e}"}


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
    return {"status": "CodeSync running"}


@app.get("/problems")
def list_problems():
    return [
        {"id": p["id"], "title": p["title"], "difficulty": p["difficulty"]}
        for p in PROBLEMS
    ]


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
        raise HTTPException(403, "Only the interviewer can submit a score")
    problem = PROBLEMS_BY_ID.get(room["problem_id"])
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
        room["code"] = str(msg.get("code", ""))[:50000]
        await broadcast(room, {"type": "code", "code": room["code"]}, exclude=ws)

    elif kind == "language":
        lang = msg.get("language")
        if room["locked"] or lang not in STARTERS:
            return
        old_starter = STARTERS.get(room["language"])
        room["language"] = lang
        if room["code"].strip() in ("", (old_starter or "").strip()):
            room["code"] = STARTERS[lang]
        await broadcast(room, state_msg(room))

    elif kind == "select_problem":
        if role != "interviewer" or room["started_at"]:
            return
        if msg.get("problem_id") in PROBLEMS_BY_ID:
            room["problem_id"] = msg["problem_id"]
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
    role = "interviewer" if token and token == room["host_token"] else "candidate"
    info = {"name": name[:30] or "Guest", "role": role}
    room["clients"][ws] = info
    if role == "candidate":
        room["candidate_name"] = info["name"]
    await ws.send_json({"type": "welcome", "role": role})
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
