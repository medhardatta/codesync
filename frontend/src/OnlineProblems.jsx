import { useEffect, useState } from "react";
import { API } from "./config";

// Lets the interviewer search thousands of real problems (Codeforces) by name, level and topic.
export default function OnlineProblems({ onPick }) {
  const [q, setQ] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [tag, setTag] = useState("");
  const [tags, setTags] = useState([]);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const ctrl = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      setError("");
      try {
        const params = new URLSearchParams({ q, difficulty, tag, limit: "30" });
        const res = await fetch(`${API}/online/problems?${params}`, { signal: ctrl.signal });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || "Could not load problems");
        }
        const data = await res.json();
        setItems(data.problems);
        setTotal(data.total);
        if (data.tags && data.tags.length) setTags(data.tags);
      } catch (e) {
        if (e.name !== "AbortError") setError(e.message);
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [q, difficulty, tag]);

  return (
    <div className="online">
      <input
        placeholder="Search by name or id (e.g. 4A)"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <div className="online-row">
        <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
          <option value="">Any level</option>
          <option value="Easy">Easy</option>
          <option value="Medium">Medium</option>
          <option value="Hard">Hard</option>
        </select>
        <select value={tag} onChange={(e) => setTag(e.target.value)}>
          <option value="">Any topic</option>
          {tags.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </div>

      <div className="online-list">
        {loading && <p className="muted">Loading problems...</p>}
        {error && <p className="error">{error}</p>}
        {!loading && !error && items.length === 0 && (
          <p className="muted">No problems match your search.</p>
        )}
        {items.map((p) => (
          <div className="online-item" key={p.key}>
            <div className="online-title">
              {p.name}
              <span className={`badge diff ${p.difficulty.toLowerCase()}`}>
                {p.rating || p.difficulty}
              </span>
            </div>
            <div className="muted">
              {p.code} · {p.tags.slice(0, 3).join(", ") || "no topics"} · solved by{" "}
              {p.solved.toLocaleString()}
            </div>
            <button className="small" onClick={() => onPick(p)}>
              Select
            </button>
          </div>
        ))}
      </div>
      {!error && (
        <p className="muted">
          Showing {items.length} of {total.toLocaleString()} Codeforces problems
        </p>
      )}
    </div>
  );
}
