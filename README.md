# CodeSync: Live Interview Platform

A real-time technical interview platform. An interviewer and a candidate share a live code editor, work on a
problem against a timer, run code in several languages, and finish with a scored, saved summary.

<!-- Add a short GIF or screenshot of two browser windows syncing here -->

## Features

- **Live shared editor** (Monaco) synced over WebSockets, with a "who is typing" tag
- **Roles:** the interviewer creates the room and shares a candidate link and an interviewer link. Several
  interviewers can join, each with their own name. Interviewers are view-only by default and can switch editing on.
- **Problems:** 12 built-in problems, a browser for thousands of Codeforces problems (search, level, topic),
  or add your own (paste a LeetCode/HackerRank link or the statement)
- **Interview timer** kept on the server, with auto-lock when time is up
- **Run code** in Python, C++, C, Java and JavaScript; output is shared with everyone in the room
- **Scoring and summary:** the interviewer rates problem solving, code quality and communication; the session
  (final code, scores, comments) is saved and shown on a printable summary page

## Tech stack

| Part | Tools |
|---|---|
| Frontend | React, Vite, Monaco Editor, React Router |
| Backend | Python, FastAPI, WebSockets |
| Storage | SQLite (saved summaries); rooms live in memory |
| Code execution | subprocesses with time, output, memory, file and network limits (Linux) |

## Run it locally (Windows)

You need Python 3.10+, Node.js, and optionally `g++`/`gcc` (MSYS2), a JDK (Java) for those languages.

```powershell
git clone https://github.com/medhardatta/codesync.git
cd codesync

# Terminal 1 - backend
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --port 8000

# Terminal 2 - frontend
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server forwards API and WebSocket traffic to the backend, so only port 5173 is
needed. To let someone on another network join, run a tunnel such as
`cloudflared tunnel --url http://127.0.0.1:5173` and open the address it prints.

## Security

Running other people's code is risky, so the backend limits what a program can do:

- 10 second time limit; programs that print more than 1 MB are stopped
- Memory limit (512 MB for Python/C/C++, heap limits for Java/JavaScript), 50 MB file size limit (Linux)
- Programs see only a minimal set of environment variables, never the server's secrets
- No network access for programs when the Linux kernel allows it
- At most 3 programs at once, 20 runs per minute per room, message size and flood limits
- Optional access code for creating rooms, per-IP limits, a cap on rooms and people per room, idle rooms cleaned up

**Known limits:** inside the app, programs can still read files the server user can read, so deploy the provided
`backend/Dockerfile` (non-root user, no secrets inside) and run the container with a read-only filesystem and CPU/memory
caps. On Windows the memory and network limits are not available, so only share links with people you trust.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `CODESYNC_ACCESS_CODE` | empty | If set, creating a room requires this code |
| `CODESYNC_ALLOWED_ORIGINS` | `*` | Websites allowed to call the API (comma separated) |
| `CODESYNC_TRUST_PROXY` | off | Set to `1` behind a trusted proxy to use the real client IP |
| `CODESYNC_MAX_ROOMS` | 200 | Rooms the server will hold |
| `CODESYNC_MAX_CLIENTS` | 12 | People per room |
| `CODESYNC_ROOMS_PER_HOUR` | 60 | Rooms one IP address may create per hour |
| `CODESYNC_RUNS_PER_MINUTE` | 20 | Runs per room per minute |
| `CODESYNC_MAX_CONCURRENT_RUNS` | 3 | Programs running at the same time |
| `CODESYNC_MEMORY_MB` | 512 | Memory limit per program (Python, C, C++) |
| `CODESYNC_MAX_PROCESSES` | 0 (off) | Process limit per program (the Docker image sets 512) |
| `CODESYNC_DB_PATH` | `backend/codesync.db` | Where summaries are stored |

## Project layout

```
backend/    FastAPI app (main.py), Dockerfile
frontend/   React app (src/Room.jsx is the interview room)
start-codesync.bat   Windows launcher for the backend, frontend and tunnel
```

## Status and ideas

Works locally and over a tunnel. Next: deploy the backend (Docker) and frontend, automatic test-case checking for
the built-in problems, private interviewer notes, and saving rooms in the database so a restart does not clear them.
