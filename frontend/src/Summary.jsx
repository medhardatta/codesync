import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { API } from "./config";
import { copyText } from "./clipboard";

const LANG_LABEL = { python: "Python", cpp: "C++", c: "C", java: "Java", javascript: "JavaScript" };

function ScoreBar({ label, value }) {
  return (
    <div className="bar-row">
      <span className="bar-label">{label}</span>
      <div className="bar">
        <div className="bar-fill" style={{ width: `${(value / 5) * 100}%` }} />
      </div>
      <span className="bar-value">{value}/5</span>
    </div>
  );
}

export default function Summary() {
  const { roomId } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetch(`${API}/sessions/${roomId}`)
      .then((res) => {
        if (res.status === 404) throw new Error("notfound");
        if (!res.ok) throw new Error("failed");
        return res.json();
      })
      .then(setData)
      .catch((e) =>
        setError(
          e.message === "notfound"
            ? "No saved summary for this link yet."
            : "Could not reach the server. Is the backend running?"
        )
      );
  }, [roomId]);

  async function copyLink() {
    const ok = await copyText(window.location.href);
    if (!ok) window.prompt("Copy this link:", window.location.href);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  if (error) {
    return (
      <div className="home">
        <h1>Summary</h1>
        <p className="error">{error}</p>
        <Link to="/">Back to home</Link>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="home">
        <p className="muted">Loading...</p>
      </div>
    );
  }

  return (
    <div className="summary">
      <div className="summary-top">
        <div>
          <h1>Interview summary</h1>
          <p className="muted">
            {new Date(data.created_at * 1000).toLocaleString()} · Room {data.room_id}
          </p>
        </div>
        <div className="summary-actions no-print">
          <button className="small" onClick={copyLink}>
            {copied ? "Copied!" : "Copy link"}
          </button>
          <button className="small" onClick={() => window.print()}>
            Print / Save as PDF
          </button>
          <Link to="/">New interview</Link>
        </div>
      </div>

      <div className="summary-grid">
        <div className="card">
          <h2>Candidate</h2>
          <p className="big">{data.candidate}</p>
          <p className="muted">
            Problem: {data.problem_title} · {LANG_LABEL[data.language] || data.language}
          </p>
        </div>

        <div className="card">
          <h2>Score: {data.total} / 15</h2>
          <ScoreBar label="Problem solving" value={data.problem_solving} />
          <ScoreBar label="Code quality" value={data.code_quality} />
          <ScoreBar label="Communication" value={data.communication} />
        </div>
      </div>

      <div className="card">
        <h2>Interviewer comments</h2>
        <p className="comments">{data.comments || "No comments."}</p>
      </div>

      <div className="card">
        <h2>Final code</h2>
        <pre className="code-view">{data.code}</pre>
      </div>

      {data.output && (
        <div className="card">
          <h2>Last output</h2>
          <pre className="code-view">{data.output}</pre>
        </div>
      )}
    </div>
  );
}
