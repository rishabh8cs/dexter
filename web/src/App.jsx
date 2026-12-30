import { useEffect, useRef, useState } from "react";
import saved from "./saved.json";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

const EXAMPLES = [
  "Flag large transactions",
  "Show all refunds",
  "Show the spending pattern for Tarnwood Systems",
  "Find possible test charges on stolen cards",
];

async function post(path, body) {
  const res = await fetch(API + path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));   // a gateway error page is not JSON
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong");
  return data;
}

// Pixel runner and flag, drawn with the same blocks as the Labs home page.
const RUNNER = [
  [27, 0, 36, "#e5322d"], [18, 9, 54, "#e5322d"], [18, 18, 18, "#ffd3a1"], [36, 18, 9, "#111"],
  [45, 18, 9, "#ffd3a1"], [54, 18, 9, "#111"], [63, 18, 9, "#ffd3a1"], [18, 27, 54, "#ffd3a1"],
  [27, 36, 36, "#ffd3a1"], [9, 45, 72, "#e5322d"], [0, 54, 9, "#ffd3a1"], [9, 54, 72, "#e5322d"],
  [81, 54, 9, "#ffd3a1"], [0, 63, 9, "#ffd3a1"], [18, 63, 54, "#e5322d"], [81, 63, 9, "#ffd3a1"],
  [18, 72, 54, "#1f3fae"], [18, 81, 18, "#1f3fae"], [54, 81, 18, "#1f3fae"], [9, 90, 27, "#5a2d12"],
  [54, 90, 27, "#5a2d12"],
];

function Scene({ busy }) {
  return (
    <svg className="scene" width="300" height="132" viewBox="0 0 300 132" shapeRendering="crispEdges" aria-hidden="true">
      <g className={busy ? "hop" : undefined} transform="translate(30 33)">
        {RUNNER.map(([x, y, w, fill]) => <rect key={`${x}-${y}`} x={x} y={y} width={w} height="9" fill={fill} />)}
      </g>
      <g>
        <rect x="160" y="60" width="38" height="30" fill="#f08a1d" />
        <rect x="200" y="60" width="38" height="30" fill="#ffcb2e" />
        <rect x="262" y="0" width="8" height="132" fill="#fff" />
        <rect x="210" y="0" width="52" height="36" fill="#e5322d" />
        <path d="M233 6h6v6h12v6h-6v6h3v6h-6v-6h-6v6h-6v-6h3v-6h-6v-6h12z" fill="#ffdf3a" />
      </g>
    </svg>
  );
}

const count = (n) => `${n} ${n === 1 ? "row" : "rows"}`;

function csv(rows) {
  const cell = (v) => {
    let s = v === "None" ? "" : v;
    if (/^[=+@\t\r]|^-(?![\d.]+$)/.test(s)) s = "'" + s;      // stop spreadsheets reading a cell as a formula
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  const columns = Object.keys(rows[0]);
  return [columns, ...rows.map((r) => columns.map((c) => r[c]))].map((line) => line.map(cell).join(",")).join("\r\n");
}

function download(name, rows) {
  const url = URL.createObjectURL(new Blob([csv(rows)], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name?.replace(/[^\w-]+/g, "_") || "dexter"}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Steps({ turn }) {
  const { status, attempts, model, sources, errors, total } = turn;
  const failed = status === "failed";
  const tries = `${attempts} ${attempts === 1 ? "try" : "tries"}`;
  const call = {
    waiting_for_approval: ["wait", "Waiting for you"],
    approved: ["done", "Approved"],
    rejected: ["stop", "Rejected"],
    failed: ["skip", "Nothing to approve"],
  }[status] || ["skip", status];
  const steps = [
    ["done", "Specs read", sources.join(", ") || (model === "cache" ? "Not needed" : "none")],
    ["done", "Rule written", model === "cache" ? "Reused rule" : `${model === "fallback" ? "Backup model" : "Main model"}, ${tries}`],
    failed ? ["stop", "Check failed", errors?.join(" ")] : ["done", "Check passed", "Read-only SQL"],
    failed ? ["skip", "Preview", "Not run"] : ["done", "Preview", `${count(total)} found`],
    [call[0], "Your call", call[1]],
  ];
  return (
    <ol className="steps">
      {steps.map(([state, name, detail]) => (
        <li key={name} className={state}>
          <b>{name}</b>
          <span>{detail}</span>
        </li>
      ))}
    </ol>
  );
}

function Rows({ rows, total, open }) {
  if (!rows?.length) return <p className="small">No rows match this rule.</p>;
  const columns = Object.keys(rows[0]);
  return (
    <>
      <div className="scroll" tabIndex="0" role="region" aria-label="Preview rows">
        <table>
          <thead><tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {columns.map((c) => <td key={c}>{r[c] === "None" ? <i>missing</i> : r[c]}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small">Sample: {rows.length} of {count(total)}.{open && " Approve the rule to get the file."}</p>
    </>
  );
}

// The server is free, so it sleeps. Ask until it answers.
function useServer() {
  const [server, setServer] = useState("checking");
  useEffect(() => {
    let timer;
    const slow = setTimeout(() => setServer((s) => (s === "ready" ? s : "waking")), 2500);
    const ask = async () => {
      try {
        if ((await fetch(API + "/api/health")).ok) return setServer("ready");
      } catch { /* still asleep */ }
      timer = setTimeout(ask, 3000);
    };
    ask();
    return () => { clearTimeout(slow); clearTimeout(timer); };
  }, []);
  return server;
}

// A real run, recorded earlier, for when the server is asleep or out of requests.
function Saved() {
  return (
    <details>
      <summary>See a saved example run</summary>
      <div className="saved">
        <p className="you">{saved.ask}</p>
        <p className="small">{saved.rule.explanation}</p>
        <div className="rule"><pre><code>{saved.rule.sql}</code></pre></div>
        <Rows rows={saved.rows} total={saved.total} open={false} />
      </div>
    </details>
  );
}

// Past chats stay in this browser. The site has no logins, so the server cannot know whose they are.
const CHATS = "dexter-chats", OPEN = "dexter-open", KEEP = 10;

function loadChats() {
  try {
    const chats = JSON.parse(localStorage.getItem(CHATS));
    return Array.isArray(chats) ? chats.filter((c) => c?.turns?.length) : [];
  } catch { return []; }                               // storage is blocked or damaged
}

function loadOpen() {
  try { return localStorage.getItem(OPEN); } catch { return null; }
}

function keep(name, value) {
  try {
    if (value) localStorage.setItem(name, value);
    else localStorage.removeItem(name);
  } catch { /* blocked or full: the page works, history does not */ }
}

export default function App() {
  const server = useServer();
  const [text, setText] = useState("");
  const [chats, setChats] = useState(loadChats);
  const [openId, setOpenId] = useState(loadOpen);
  const chat = chats.find((c) => c.id === openId);
  const turns = chat?.turns ?? [];
  const threadId = chat?.thread ?? null;
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const latest = useRef(null);
  const alert = useRef(null);
  const seen = useRef(0);

  useEffect(() => {                                   // jump to a new request or answer, not after a failure
    if (pending || turns.length > seen.current) latest.current?.scrollIntoView({ block: "start" });
    seen.current = turns.length;
  }, [openId, turns.length, pending]);

  useEffect(() => { keep(CHATS, chats.length ? JSON.stringify(chats) : null); }, [chats]);
  useEffect(() => { keep(OPEN, openId); }, [openId]);

  useEffect(() => {                                   // another tab saved, so do not overwrite its chats
    const sync = (e) => { if (e.key === CHATS || e.key === null) setChats(loadChats()); };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  useEffect(() => {
    if (error) alert.current?.scrollIntoView({ block: "nearest" });
  }, [error]);

  async function run(fn) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (e) { setError(e.message); }
    setBusy(false);
  }

  const send = (e) => {
    e.preventDefault();
    run(async () => {
      const message = text.trim();
      if (!message) return;
      const history = turns.slice(-3).flatMap((t) => [
        { role: "user", content: t.ask },
        { role: "assistant", content: t.kind === "reply" ? t.reply.slice(0, 500) : "Dexter wrote a rule." },
      ]);                                              // never send SQL or rows back to the chat model
      setPending(message);
      try {
        const r = await post("/api/chat", { message, thread_id: threadId, history });
        const id = chat?.id ?? Date.now().toString(36);
        setChats((list) => {                            // the chat just used goes to the top
          const old = list.find((c) => c.id === id);
          const next = { id, thread: r.thread_id, turns: [...(old?.turns ?? []), { ask: message, ...r }] };
          return [next, ...list.filter((c) => c.id !== id)].slice(0, KEEP);
        });
        setOpenId(id);
        setText("");
      } finally {
        setPending("");
      }
    });
  };

  const rule = turns.findLastIndex((t) => t.kind !== "reply");     // the only turn that can still be approved

  const decide = (approved) => run(async () => {
    const r = await post("/api/decision", { thread_id: threadId, rule_id: turns[rule].rule.id, approved });
    setChats((list) => list.map((c) => (c.id !== chat.id ? c
      : { ...c, turns: c.turns.map((x, i) => (i === rule ? { ...x, ...r } : x)) })));
  });

  const show = (id) => {
    seen.current = 0;                                   // so the page jumps to the end of that chat
    setOpenId(id);
    setText("");
    setError("");
  };

  const forget = () => {
    if (!window.confirm("Delete all past chats from this browser?")) return;
    setChats([]);
    show(null);
  };

  const started = turns.length > 0 || pending;

  return (
    <>
      <header>
        <div className="in">
          <nav aria-label="Main">
            <a href="https://rishabhv.com">Rishabh Verma</a>
            <a href="https://labs.rishabhv.com">Labs</a>
            <a href="https://github.com/rishabh8cs/dexter">Code</a>
          </nav>
          <div className="lead">
            <div>
              <h1>Level 2: Dexter</h1>
              <p>Ask for a data rule in plain English. Dexter writes the SQL, shows a sample and releases the file after you approve. All data here is made up.</p>
            </div>
            <Scene busy={busy} />
          </div>
        </div>
        <div className="grass" />
      </header>

      <main className="in">
        <div aria-live="polite">
          <p className="dexter">Hi, what can I do for you? I can turn a plain-English request about the card data into a file.</p>
          {turns.map((t, i) => {
            const last = i === turns.length - 1;
            const open = i === rule && t.status === "waiting_for_approval";
            if (t.kind === "reply") {
              return (
                <div className="talk" key={i} ref={last && !pending ? latest : null}>
                  <p className="you">{t.ask}</p>
                  <p className="dexter">{t.reply}</p>
                </div>
              );
            }
            return (
              <article key={i} ref={last && !pending ? latest : null}>
                <h2>{t.ask}</h2>
                <Steps turn={i !== rule && t.status === "waiting_for_approval" ? { ...t, status: "not decided" } : t} />
                {t.reused_from && <p>Reused from: {t.reused_from}</p>}
                <div className="rule">
                  {t.rule?.explanation && <p>{t.rule.explanation}</p>}
                  <pre><code>{t.rule?.sql}</code></pre>
                </div>
                {t.status !== "failed" && t.status !== "approved" && <Rows rows={t.rows} total={t.total} open={open} />}
                {t.status === "approved" && (t.file.length ? (
                  <div className="btns">
                    <button className="btn" onClick={() => download(t.rule.name, t.file)}>Download CSV</button>
                    <span className="small">{count(t.file.length)}</span>
                  </div>
                ) : <p className="small">No rows match this rule, so there is no file.</p>)}
                {open && (
                  <div className="btns">
                    <button className="btn" disabled={busy} onClick={() => decide(true)}>Approve rule</button>
                    <button className="btn plain" disabled={busy} onClick={() => decide(false)}>Reject</button>
                  </div>
                )}
              </article>
            );
          })}
          {pending && (
            <div className="talk" ref={latest}>
              <p className="you">{pending}</p>
              <p className="working"><i /><i /><i />Thinking</p>
            </div>
          )}
        </div>

        <form onSubmit={send}>
          <label htmlFor="ask">{started ? "Reply, or ask for something else" : "Your message"}</label>
          <div className="ask">
            <input id="ask" value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
                   required autoComplete="off" placeholder={started ? "Now only the ones in USD" : "Say hi, or ask for data"} />
            <button className="btn" disabled={busy || server !== "ready"}>{busy ? "Working..." : "Send"}</button>
          </div>
          {server === "waking" && <p role="status">Waking the server. The first visit takes about a minute.</p>}
          <p className="small">Do not type private or personal data. Messages are sent to AI services.</p>
          {error && <p role="alert" ref={alert}>{error.replace(/\.$/, "")}. Try again.</p>}
          {started ? (
            <button type="button" className="link" disabled={busy} onClick={() => show(null)}>Start a new chat</button>
          ) : (
            <ul className="examples">
              {EXAMPLES.map((x) => (
                <li key={x}><button type="button" onClick={() => { setText(x); document.getElementById("ask").focus(); }}>{x}</button></li>
              ))}
            </ul>
          )}
        </form>
        {chats.length > 0 && (
          <section className="past" aria-label="Past chats">
            <h2>Past chats</h2>
            <ul>
              {chats.map((c) => (
                <li key={c.id}>
                  <button type="button" className="link" disabled={busy} aria-current={c.id === openId ? "true" : undefined}
                          onClick={() => show(c.id)}>{c.turns[0].ask}</button>
                </li>
              ))}
            </ul>
            <p className="small">This list is saved in this browser. Dexter's server also stores requests, and deleting the list does not remove them. <button type="button" className="link" disabled={busy} onClick={forget}>Delete history</button></p>
          </section>
        )}
        {(server === "waking" || error.includes("today's requests")) && <Saved />}
      </main>

      <footer>
        <div className="in">
          <nav aria-label="Footer">
            <a href="https://rishabhv.com">rishabhv.com</a>
            <a href="https://github.com/rishabh8cs">GitHub</a>
            <a href="https://linkedin.com/in/r-verma">LinkedIn</a>
          </nav>
        </div>
      </footer>
    </>
  );
}
