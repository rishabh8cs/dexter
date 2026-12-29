import { useState } from "react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function post(path, body) {
  const res = await fetch(API + path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong");
  return data;
}

export default function App() {
  const [text, setText] = useState("");
  const [turns, setTurns] = useState([]);
  const [threadId, setThreadId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(fn) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (e) { setError(e.message); }
    setBusy(false);
  }

  const send = (e) => {
    e.preventDefault();
    run(async () => {
      const r = await post("/api/chat", { message: text, thread_id: threadId });
      setThreadId(r.thread_id);
      setTurns((t) => [...t, { ask: text, ...r }]);
      setText("");
    });
  };

  const decide = (approved) => run(async () => {
    const r = await post("/api/decision", { thread_id: threadId, approved });
    setTurns((t) => [...t.slice(0, -1), { ...t[t.length - 1], ...r }]);
  });

  return (
    <main>
      <h1>Dexter</h1>
      <p>Ask for a data rule in plain English. All data here is made up.</p>
      {turns.map((t, i) => (
        <article key={i}>
          <h2>{t.ask}</h2>
          <pre>{t.rule?.sql}</pre>
          <p>{t.status} · {t.model} model · {t.attempts} attempt(s) · sources: {t.sources.join(", ")}</p>
          <pre>{t.rows?.map((r) => Object.values(r).join(" | ")).join("\n")}</pre>
          {i === turns.length - 1 && t.status === "waiting_for_approval" && (
            <p>
              <button disabled={busy} onClick={() => decide(true)}>Approve</button>{" "}
              <button disabled={busy} onClick={() => decide(false)}>Reject</button>
            </p>
          )}
        </article>
      ))}
      <form onSubmit={send}>
        <input value={text} onChange={(e) => setText(e.target.value)} minLength={3} maxLength={500}
               required aria-label="Your request" placeholder="Flag large transactions" />
        <button disabled={busy}>{busy ? "Working..." : "Send"}</button>
      </form>
      {error && <p role="alert">{error}</p>}
    </main>
  );
}