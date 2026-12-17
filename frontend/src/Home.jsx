import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { API } from "./config";

export default function Home() {
  const nav = useNavigate();
  const [name, setName] = useState(localStorage.getItem("cs_name") || "");
  const [minutes, setMinutes] = useState(30);
  const [joinCode, setJoinCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function createRoom() {
    if (!name.trim()) return setError("Enter your name first");
    setBusy(true);
    setError("");
    try {
      const res = await fetch(`${API}/rooms`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ duration_minutes: Number(minutes) }),
      });
      if (!res.ok) throw new Error("bad response");
      const data = await res.json();
      localStorage.setItem("cs_name", name.trim());
      sessionStorage.setItem(`cs_name_${data.room_id}`, name.trim());
      sessionStorage.setItem(`cs_host_${data.room_id}`, data.host_token);
      nav(`/room/${data.room_id}`);
    } catch {
      setError("Could not reach the server. Is the backend running?");
    } finally {
      setBusy(false);
    }
  }

  async function joinRoom() {
    if (!name.trim()) return setError("Enter your name first");
    // Accepts a full link (candidate or interviewer) or just the room code.
    let id = joinCode.trim();
    let host = "";
    try {
      const u = new URL(id);
      host = u.searchParams.get("host") || "";
      id = u.pathname.split("/").filter(Boolean).pop() || "";
    } catch {
      id = id.split("/").filter(Boolean).pop() || "";
    }
    if (!id) return setError("Paste the room link or code");
    setBusy(true);
    setError("");
    try {
      const res = await fetch(`${API}/rooms/${id}`);
      if (res.status === 404) return setError("Room not found");
      if (!res.ok) throw new Error("bad response");
      localStorage.setItem("cs_name", name.trim());
      sessionStorage.setItem(`cs_name_${id}`, name.trim());
      if (host) sessionStorage.setItem(`cs_host_${id}`, host);
      nav(`/room/${id}`);
    } catch {
      setError("Could not reach the server. Is the backend running?");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="home">
      <h1>CodeSync</h1>
      <p className="tagline">Live technical interviews with a shared code editor.</p>

      <div className="card">
        <label>Your name</label>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Medha"
          maxLength={30}
        />
      </div>

      <div className="cols">
        <div className="card">
          <h2>I'm the interviewer</h2>
          <label>Interview length (minutes)</label>
          <input
            type="number"
            min="1"
            max="180"
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
          <button onClick={createRoom} disabled={busy}>
            Create interview room
          </button>
        </div>

        <div className="card">
          <h2>I have a link</h2>
          <label>Room link or code</label>
          <input
            value={joinCode}
            onChange={(e) => setJoinCode(e.target.value)}
            placeholder="Paste the candidate or interviewer link"
          />
          <button onClick={joinRoom} disabled={busy}>
            Join room
          </button>
        </div>
      </div>

      {error && <p className="error">{error}</p>}
    </div>
  );
}
