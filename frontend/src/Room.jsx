import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import Editor from "@monaco-editor/react";
import OnlineProblems from "./OnlineProblems";
import { API, WS } from "./config";
import { copyText } from "./clipboard";

// The backend decides which languages are offered (only the ones installed on the server).
// This list is just what shows until that answer arrives.
const FALLBACK_LANGUAGES = [
  { id: "python", label: "Python", monaco: "python" },
  { id: "cpp", label: "C++", monaco: "cpp" },
];

const STATUS_LABELS = {
  ok: "Success",
  runtime_error: "Runtime error",
  compile_error: "Compile error",
  timeout: "Time limit exceeded",
  error: "Error",
};

function fmt(sec) {
  const s = Math.max(0, Math.ceil(sec));
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

// "https://leetcode.com/problems/two-sum/" -> "Two Sum"
function titleFromUrl(url) {
  try {
    const skip = new Set(["problem", "description", "statement", "submissions", "solution", "solutions"]);
    const parts = new URL(url).pathname.split("/").filter(Boolean);
    const i = parts.indexOf("problems");
    const clean = parts.filter((p) => !skip.has(p.toLowerCase()));
    const slug = i >= 0 ? parts[i + 1] : clean[clean.length - 1];
    if (!slug || slug.length < 3 || /^\d+$/.test(slug)) return "";
    return slug.replace(/[-_]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  } catch {
    return "";
  }
}

function Rating({ label, value, onChange }) {
  return (
    <div className="rating">
      <label>{label}</label>
      <div className="rating-buttons">
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            className={`rate ${value === n ? "on" : ""}`}
            onClick={() => onChange(n)}
          >
            {n}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function Room() {
  const { roomId } = useParams();
  // The name and interviewer token are kept per browser TAB (sessionStorage),
  // so every person who opens a link is asked for their own name, even on the same computer.
  const [name, setName] = useState(sessionStorage.getItem(`cs_name_${roomId}`) || "");
  const [draft, setDraft] = useState("");

  // Interviewer invite links look like /room/<id>?host=<token>.
  // Save the token BEFORE the session connects, so this person joins as an interviewer.
  useState(() => {
    const host = new URLSearchParams(window.location.search).get("host");
    if (host) sessionStorage.setItem(`cs_host_${roomId}`, host);
    return true;
  });
  useEffect(() => {
    if (window.location.search.includes("host=")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  // Everyone who opens a room link is asked for their own name first.
  if (!name) {
    const joiningAs = sessionStorage.getItem(`cs_host_${roomId}`) ? "interviewer" : "candidate";
    const confirmName = () => {
      const n = draft.trim();
      if (!n) return;
      sessionStorage.setItem(`cs_name_${roomId}`, n);
      localStorage.setItem("cs_name", n);
      setName(n);
    };
    return (
      <div className="home">
        <h1>CodeSync</h1>
        <p className="tagline">
          You are joining as an <span className={`badge ${joiningAs}`}>{joiningAs}</span>
        </p>
        <div className="card">
          <label>Your name</label>
          <input
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && confirmName()}
            placeholder="Type your name"
            maxLength={30}
          />
          <button onClick={confirmName}>Join room</button>
        </div>
      </div>
    );
  }

  return <Session roomId={roomId} name={name} />;
}

function Session({ roomId, name }) {
  const token = sessionStorage.getItem(`cs_host_${roomId}`) || "";
  const wsRef = useRef(null);
  const codeRef = useRef("");
  const languageRef = useRef("python");
  const firstStateRef = useRef(true);
  const endAtRef = useRef(null);
  const toastTimer = useRef(null);

  const [code, setCode] = useState("");
  const [language, setLanguage] = useState("python");
  const [users, setUsers] = useState([]);
  const [role, setRole] = useState("");
  const [locked, setLocked] = useState(false);
  const [status, setStatus] = useState("connecting");
  const [notFound, setNotFound] = useState(false);
  const [copied, setCopied] = useState("");

  const [problem, setProblem] = useState(null);
  const [problems, setProblems] = useState([]);
  const [started, setStarted] = useState(false);
  const [remaining, setRemaining] = useState(0);
  const [output, setOutput] = useState(null);
  const [running, setRunning] = useState(false);
  const [stdin, setStdin] = useState("");
  const [toast, setToast] = useState("");

  const nav = useNavigate();
  const [scores, setScores] = useState({ ps: 0, cq: 0, cm: 0 });
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [customProblems, setCustomProblems] = useState([]);
  const [showAdd, setShowAdd] = useState(false);
  const [showOnline, setShowOnline] = useState(false);
  const [typing, setTyping] = useState(null);
  const [languages, setLanguages] = useState(FALLBACK_LANGUAGES);
  const typingTimer = useRef(null);
  const [interviewerEdit, setInterviewerEdit] = useState(false);
  const [newProblem, setNewProblem] = useState({ title: "", difficulty: "Medium", url: "", statement: "" });

  function flash(message) {
    setToast(message);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(""), 3000);
  }

  // ---- WebSocket connection
  useEffect(() => {
    let closed = false;
    let retryTimer;

    function connect() {
      const url = `${WS}/ws/${roomId}?name=${encodeURIComponent(name)}&token=${encodeURIComponent(token)}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus("connected");
        firstStateRef.current = true;
      };

      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);

        if (m.type === "welcome") {
          setRole(m.role);
        } else if (m.type === "state") {
          // Only overwrite the editor when needed, so nobody's typing gets lost.
          const languageChanged = m.language !== languageRef.current;
          if (firstStateRef.current || languageChanged || m.locked) {
            codeRef.current = m.code;
            setCode(m.code);
            firstStateRef.current = false;
          }
          languageRef.current = m.language;
          setLanguage(m.language);
          setUsers(m.users);
          setLocked(m.locked);
          setProblem(m.problem);
          setCustomProblems(m.custom_problems || []);
          setInterviewerEdit(!!m.interviewer_edit);
          setStarted(m.started);
          setOutput(m.output);
          endAtRef.current = m.started && !m.locked ? Date.now() + m.remaining * 1000 : null;
          setRemaining(m.remaining);
        } else if (m.type === "code") {
          codeRef.current = m.code;
          setCode(m.code);
          if (m.by) {
            // Show who is typing, e.g. "Interviewer 2 · Dev is typing..."
            setTyping(m.by);
            clearTimeout(typingTimer.current);
            typingTimer.current = setTimeout(() => setTyping(null), 2000);
          }
        } else if (m.type === "running") {
          setRunning(true);
        } else if (m.type === "output") {
          setOutput(m.output);
          setRunning(false);
        } else if (m.type === "error") {
          flash(m.message);
        }
      };

      ws.onclose = async () => {
        if (closed) return;
        setStatus("reconnecting");
        try {
          const res = await fetch(`${API}/rooms/${roomId}`);
          if (res.status === 404) {
            setNotFound(true);
            return;
          }
        } catch {
          /* server down, keep retrying */
        }
        retryTimer = setTimeout(connect, 2000);
      };
    }

    connect();
    return () => {
      closed = true;
      clearTimeout(retryTimer);
      wsRef.current && wsRef.current.close();
    };
  }, [roomId, name, token]);

  // ---- Countdown (the server sends remaining seconds, we count down locally)
  useEffect(() => {
    const id = setInterval(() => {
      if (endAtRef.current) {
        setRemaining(Math.max(0, (endAtRef.current - Date.now()) / 1000));
      }
    }, 500);
    return () => clearInterval(id);
  }, []);

  // ---- Problem list (interviewer only)
  useEffect(() => {
    if (role !== "interviewer") return;
    fetch(`${API}/problems`)
      .then((r) => r.json())
      .then(setProblems)
      .catch(() => {});
  }, [role]);

  useEffect(() => {
    fetch(`${API}/languages`)
      .then((r) => r.json())
      .then((list) => Array.isArray(list) && list.length && setLanguages(list))
      .catch(() => {});
  }, []);

  function send(obj) {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
  }

  function onEditorChange(value) {
    const v = value ?? "";
    // Ignore the change event Monaco fires when we apply someone else's edit.
    if (v === codeRef.current) return;
    codeRef.current = v;
    setCode(v);
    send({ type: "code", code: v });
  }

  async function copyLink(kind) {
    const base = `${window.location.origin}/room/${roomId}`;
    const url = kind === "interviewer" ? `${base}?host=${token}` : base;
    const ok = await copyText(url);
    if (!ok) window.prompt("Copy this link:", url);
    setCopied(kind);
    setTimeout(() => setCopied(""), 1500);
    if (["localhost", "127.0.0.1"].includes(window.location.hostname)) {
      flash("This link only works on this computer. Open CodeSync with your network address to invite others.");
    }
  }

  function addProblem() {
    if (!newProblem.title.trim() || (!newProblem.statement.trim() && !newProblem.url.trim())) {
      flash("Add a title and either the statement or a link");
      return;
    }
    send({ type: "add_problem", ...newProblem });
    setNewProblem({ title: "", difficulty: "Medium", url: "", statement: "" });
    setShowAdd(false);
  }

  function pickOnline(p) {
    send({
      type: "add_problem",
      title: `${p.code}. ${p.name}`,
      difficulty: p.difficulty,
      url: p.url,
      statement:
        `Codeforces ${p.code}${p.rating ? ` · rating ${p.rating}` : ""}\n` +
        `Topics: ${p.tags.length ? p.tags.join(", ") : "-"}\n\n` +
        "Open the original problem using the link above to read the full statement. " +
        "Read the input from stdin and print the answer to stdout.",
    });
    setShowOnline(false);
  }

  function endInterview() {
    if (window.confirm("End the interview now? The editor will lock for everyone.")) {
      send({ type: "end" });
    }
  }

  async function submitScore() {
    if (!scores.ps || !scores.cq || !scores.cm) {
      flash("Give a rating (1-5) in all three areas");
      return;
    }
    setSubmitting(true);
    try {
      const res = await fetch(`${API}/rooms/${roomId}/score`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token,
          problem_solving: scores.ps,
          code_quality: scores.cq,
          communication: scores.cm,
          comments,
        }),
      });
      if (!res.ok) throw new Error("save failed");
      nav(`/summary/${roomId}`);
    } catch {
      flash("Could not save the score. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  if (notFound) {
    return (
      <div className="home">
        <h1>Room not found</h1>
        <p className="tagline">This room doesn't exist or the server was restarted.</p>
        <Link to="/">Back to home</Link>
      </div>
    );
  }

  const isInterviewer = role === "interviewer";
  const timerText = locked ? "Ended" : fmt(remaining);
  const timerWarn = started && !locked && remaining < 60;
  const canRun = !running && (!locked || isInterviewer);

  return (
    <div className="room">
      <header>
        <div className="brand">
          CodeSync <span className="muted">/ {roomId}</span>
        </div>

        <div className={`timer ${timerWarn ? "warn" : ""} ${locked ? "ended" : ""}`}>
          {timerText}
        </div>

        <div className="header-right">
          <span className={`dot ${status}`} title={status} />
          {role && <span className={`badge ${role}`}>{role}</span>}
          {locked && <span className="badge locked">locked</span>}
          {isInterviewer && !locked && !interviewerEdit && (
            <span className="badge viewonly" title="Only the candidate can type">view only</span>
          )}
          <select
            value={language}
            disabled={locked}
            onChange={(e) => send({ type: "language", language: e.target.value })}
          >
            {languages.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </select>
          {isInterviewer && (
            <>
              <button className="small" onClick={() => copyLink("candidate")}>
                {copied === "candidate" ? "Copied!" : "Candidate link"}
              </button>
              <button className="small" onClick={() => copyLink("interviewer")}>
                {copied === "interviewer" ? "Copied!" : "Interviewer link"}
              </button>
            </>
          )}
        </div>
      </header>

      {toast && <div className="toast">{toast}</div>}

      <div className="body">
        <div className="main">
          <div className="editor-wrap">
            {typing && (
              <div className={`typing-tag ${typing.role}`}>
                ✎ {typing.name} is typing...
              </div>
            )}
            <Editor
              height="100%"
              theme="vs-dark"
              language={(languages.find((l) => l.id === language) || {}).monaco || language}
              value={code}
              onChange={onEditorChange}
              options={{
                fontSize: 14,
                minimap: { enabled: false },
                automaticLayout: true,
                readOnly: locked || (role === "interviewer" && !interviewerEdit),
                scrollBeyondLastLine: false,
              }}
            />
          </div>

          <div className="console">
            <div className="console-bar">
              <button className="small" onClick={() => send({ type: "run", stdin })} disabled={!canRun}>
                {running ? "Running..." : "▶ Run"}
              </button>
              <span className="muted">Output is shared with everyone in the room</span>
            </div>
            <div className="console-body">
              <div className="stdin-col">
                <label>Input (stdin)</label>
                <textarea
                  value={stdin}
                  onChange={(e) => setStdin(e.target.value)}
                  placeholder="Optional input for your program"
                />
              </div>
              <div className="output-col">
                <label>Output</label>
                {!output ? (
                  <div className="muted">Run the code to see the output here.</div>
                ) : (
                  <div>
                    <div className="output-meta">
                      <span className={`chip ${output.status}`}>
                        {STATUS_LABELS[output.status] || output.status}
                      </span>
                      <span className="muted">
                        run by {output.ran_by}
                        {output.compile_ms !== undefined
                          ? ` · compiled in ${(output.compile_ms / 1000).toFixed(1)} s`
                          : ""}
                        {output.time_ms !== undefined ? ` · ran in ${output.time_ms} ms` : ""}
                      </span>
                    </div>
                    {output.stdout && <pre className="out">{output.stdout}</pre>}
                    {output.stderr && <pre className="out err">{output.stderr}</pre>}
                    {!output.stdout && !output.stderr && (
                      <div className="muted">(no output)</div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        <aside>
          <h3>Problem</h3>

          {isInterviewer && !locked && (
            <label className="edit-toggle">
              <input
                type="checkbox"
                checked={interviewerEdit}
                onChange={(e) =>
                  send({ type: "set_interviewer_edit", enabled: e.target.checked })
                }
              />
              Interviewers can edit the code
            </label>
          )}

          {isInterviewer && !started && !locked && (
            <div className="controls">
              <select
                value={problem ? problem.id : ""}
                onChange={(e) =>
                  e.target.value &&
                  send({ type: "select_problem", problem_id: Number(e.target.value) })
                }
              >
                <option value="">Choose a problem...</option>
                {problems.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title} ({p.difficulty})
                  </option>
                ))}
                {customProblems.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title} ({p.difficulty}) - custom
                  </option>
                ))}
              </select>
              <button onClick={() => send({ type: "start" })} disabled={!problem}>
                Start interview
              </button>
              <button className="link-btn" onClick={() => setShowOnline(!showOnline)}>
                {showOnline ? "Close online problems" : "🌐 Browse thousands of online problems"}
              </button>
              {showOnline && <OnlineProblems onPick={pickOnline} />}
              <button className="link-btn" onClick={() => setShowAdd(!showAdd)}>
                {showAdd ? "Cancel" : "+ Add your own problem (e.g. from LeetCode)"}
              </button>
              {showAdd && (
                <div className="add-problem">
                  <input
                    placeholder="Problem title"
                    value={newProblem.title}
                    maxLength={120}
                    onChange={(e) => setNewProblem({ ...newProblem, title: e.target.value })}
                  />
                  <select
                    value={newProblem.difficulty}
                    onChange={(e) => setNewProblem({ ...newProblem, difficulty: e.target.value })}
                  >
                    <option>Easy</option>
                    <option>Medium</option>
                    <option>Hard</option>
                  </select>
                  <input
                    placeholder="Link, e.g. https://leetcode.com/problems/... (optional)"
                    value={newProblem.url}
                    onChange={(e) => setNewProblem({ ...newProblem, url: e.target.value })}
                    onBlur={() =>
                      setNewProblem((p) => ({ ...p, title: p.title || titleFromUrl(p.url) }))
                    }
                  />
                  <textarea
                    placeholder="Paste the problem statement, input format and examples"
                    value={newProblem.statement}
                    maxLength={6000}
                    onChange={(e) => setNewProblem({ ...newProblem, statement: e.target.value })}
                  />
                  <button onClick={addProblem}>Add and select</button>
                </div>
              )}
            </div>
          )}

          {isInterviewer && started && !locked && (
            <div className="controls">
              <button className="danger" onClick={endInterview}>
                End interview
              </button>
            </div>
          )}

          {problem ? (
            <div className="problem">
              <div className="problem-title">
                {problem.title}
                <span className={`badge diff ${problem.difficulty.toLowerCase()}`}>
                  {problem.difficulty}
                </span>
              </div>
              {problem.url && (
                <a className="problem-link" href={problem.url} target="_blank" rel="noreferrer">
                  Open original problem ↗
                </a>
              )}
              <pre className="statement">{problem.statement}</pre>
            </div>
          ) : (
            <p className="muted">
              {isInterviewer
                ? "Pick a problem to begin."
                : "Waiting for the interviewer to pick a problem."}
            </p>
          )}

          {!isInterviewer && !started && !locked && (
            <p className="muted">The timer starts when the interviewer begins.</p>
          )}

          {locked && isInterviewer && (
            <div className="score-form">
              <h3>Score the candidate</h3>
              <Rating
                label="Problem solving"
                value={scores.ps}
                onChange={(n) => setScores({ ...scores, ps: n })}
              />
              <Rating
                label="Code quality"
                value={scores.cq}
                onChange={(n) => setScores({ ...scores, cq: n })}
              />
              <Rating
                label="Communication"
                value={scores.cm}
                onChange={(n) => setScores({ ...scores, cm: n })}
              />
              <label>Comments</label>
              <textarea
                value={comments}
                onChange={(e) => setComments(e.target.value)}
                placeholder="Strengths, weaknesses, hiring recommendation..."
                maxLength={2000}
              />
              <button onClick={submitScore} disabled={submitting}>
                {submitting ? "Saving..." : "Save score & view summary"}
              </button>
            </div>
          )}

          {locked && !isInterviewer && (
            <p className="ended-note">Interview ended. Thank you for your time!</p>
          )}

          <h3 className="gap">In this room</h3>
          <ul>
            {users.map((u, i) => (
              <li key={i}>
                {u.name} <span className={`badge ${u.role}`}>{u.role}</span>
                {typing && typing.name === u.name && typing.role === u.role && (
                  <span className="typing-dot" title="typing" />
                )}
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </div>
  );
}
