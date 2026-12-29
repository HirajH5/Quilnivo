"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import {
  ArrowUp,
  BookOpen,
  Check,
  ArrowDown,
  LoaderCircle,
  PanelLeftClose,
  PanelLeftOpen,
  Paperclip,
  ShieldCheck,
  Menu,
  FileSearch,
  LockKeyhole,
  CircleHelp,
  CloudUpload,
  Columns2,
  Files,
  BookmarkPlus,
  Library,
  LogIn,
  LogOut,
  FileText,
  MessageSquare,
  Plus,
  Sparkles,
  Table2,
  Trash2,
  X,
} from "lucide-react";
import { Aurora } from "./aurora";
import { LoginPage } from "./login-page";
import {
  Response,
  Thinking,
  motion,
  type Section,
  type Result,
  type Reasoning,
} from "./response";
import { api, connectLibrary, forgetSession } from "./api";

type Doc = {
  saved_id?: string;
  id: string;
  name: string;
  units: number;
  ocr_pages: number;
  table_count: number;
};
type Grid = { name: string; location: string; rows: string[][] };
type Status = { ai: boolean; library: { url: string; key: string } | null };
const tabs = [
  ["Chat", MessageSquare],
  ["Text", BookOpen],
  ["Tables", Table2],
] as const;
const actions = [
  ["ask", MessageSquare, "Ask", "Find specific details"],
  ["summary", Sparkles, "Summarize", "Cover every section"],
  ["compare", Columns2, "Compare", "Find key differences"],
] as const;
type Mode = (typeof actions)[number][0];
const reasoningOptions = [
  ["factual", "Factual", "Only facts stated in the files"],
  ["analytical", "Analytical", "Draw conclusions from cited evidence"],
  ["advisory", "Advisory", "Add suggestions using general knowledge"],
] as const;
function defaultReasoning(mode: Mode, count: number): Reasoning {
  return count > 1 && mode !== "summary" ? "analytical" : "factual";
}
const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Unable to complete request.";

function SourceText({ section }: { section: Section }) {
  if (!section.location.endsWith(" · Links")) return <p>{section.content}</p>;
  return (
    <p>
      {section.content.split("\n").map((line, index) => {
        const address = line.slice(line.lastIndexOf(" — ") + 3);
        const valid = /^(?:https?:\/\/|mailto:)\S+$/i.test(address);
        return (
          <span key={index}>
            {index > 0 && "\n"}
            {valid ? (
              <>
                {line.slice(0, -address.length)}
                <a href={address} rel="noopener noreferrer" target="_blank">
                  {address}
                </a>
              </>
            ) : (
              line
            )}
          </span>
        );
      })}
    </p>
  );
}

type Modal = {
  title: string;
  detail: string;
  action: string;
  password?: boolean;
  resolve: (result: string) => void;
};

export default function Workspace() {
  const [status, setStatus] = useState<Status>();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [ids, setIds] = useState<string[]>([]);
  const [tab, setTab] = useState("Chat");
  const [mode, setMode] = useState<Mode>("ask");
  const [reasoning, setReasoning] = useState<Reasoning | null>(null);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Result[]>([]);
  const [grids, setGrids] = useState<Grid[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const library = useRef<HTMLDialogElement>(null);
  const [account, setAccount] = useState("");
  const loginOpen = usePathname() === "/login";
  const signInButton = useRef<HTMLButtonElement>(null);
  const [saved, setSaved] = useState<Doc[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const [libraryBusy, setLibraryBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const help = useRef<HTMLDialogElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const entry = useRef<HTMLTextAreaElement>(null);
  const drawer = useRef<HTMLDialogElement>(null);
  const confirmation = useRef<HTMLDialogElement>(null);
  const [modal, setModal] = useState<Modal>();
  const [collapsed, setCollapsed] = useState(false);
  const [jump, setJump] = useState(false);
  const [pending, setPending] = useState("");
  const [fresh, setFresh] = useState<Result>();
  const [loading, setLoading] = useState(false);
  const follow = useRef(true);
  const [hydrated, setHydrated] = useState(false);
  const selected = docs.filter((d) => ids.includes(d.id));
  const active = selected.length > 0;
  const local = status && !status.ai;
  const answerMode = reasoning ?? defaultReasoning(mode, ids.length);
  const modeHint = reasoningOptions.find(([id]) => id === answerMode)?.[2];

  useEffect(() => {
    let live = true;
    (async () => {
      const state = await api<Status>("/health");
      if (!live) return;
      if (state.library) connectLibrary(state.library);
      setStatus(state);
      const list = await api<Doc[]>("/documents");
      if (live) {
        setDocs(list);
        try {
          const previous = JSON.parse(
            sessionStorage.getItem("quillnivo-selection") || "[]",
          ) as string[];
          const selected = previous.filter((id) =>
            list.some((d) => d.id === id),
          );
          setIds(
            selected.length ? selected : list.slice(0, 1).map((d) => d.id),
          );
        } catch {
          setIds([]);
        }
      }
    })()
      .catch((e) => live && setError(errorText(e)))
      .finally(() => live && setHydrated(true));
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    setMessages([]);
    setGrids([]);
    setSections([]);
    setFresh(undefined);
    setJump(false);
    setLoading(Boolean(ids.length));
    if (scroll.current) scroll.current.scrollTop = 0;
    if (!ids.length) return;
    const load = async () => {
      if (tab === "Tables") {
        const tables = await api<Grid[]>("/tables", { ids });
        if (live) setGrids(tables);
      } else if (tab === "Text") {
        const data = await Promise.all(
          ids.map(async (id) => {
            const name = docs.find((d) => d.id === id)?.name;
            return (await api<Section[]>("/documents/" + id + "/text")).map(
              (s) => ({ ...s, location: name + " · " + s.location }),
            );
          }),
        );
        if (live) setSections(data.flat());
      } else {
        const chat = await api<Result[]>("/history", { ids });
        if (live) setMessages(chat);
      }
    };
    load()
      .catch((e) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [ids, tab, docs]);
  function checkScroll() {
    const node = scroll.current;
    if (node)
      setJump(node.scrollHeight - node.clientHeight - node.scrollTop > 120);
  }
  useLayoutEffect(() => {
    const node = scroll.current;
    if (!node || loading || tab !== "Chat") return;
    if (pending || fresh) {
      if (follow.current) {
        const target = node.querySelector<HTMLElement>(
          pending ? ".pending" : ".message.fresh",
        );
        if (target)
          target.scrollIntoView({ block: "start", behavior: motion() });
      }
    } else if (messages.length) {
      node.scrollTop = node.scrollHeight;
    }
    checkScroll();
  }, [messages, fresh, pending, tab, loading]);

  useEffect(() => {
    const body = scroll.current?.firstElementChild;
    if (!body) return;
    const observer = new ResizeObserver(checkScroll);
    observer.observe(body);
    return () => observer.disconnect();
  }, [tab, messages, active, loading]);

  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        e.key.toLowerCase() === "o" &&
        (e.ctrlKey || e.metaKey) &&
        !loginOpen &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        if (!busy) input.current?.click();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [busy, loginOpen]);

  function ask(
    title: string,
    detail: string,
    action: string,
    password = false,
  ) {
    return new Promise<string>((resolve) =>
      setModal({ title, detail, action, password, resolve }),
    );
  }
  useEffect(() => {
    if (modal) confirmation.current?.showModal();
  }, [modal]);
  function finish(result: string) {
    confirmation.current?.close();
    modal?.resolve(result);
    setModal(undefined);
  }

  useEffect(() => {
    if (docs.length)
      sessionStorage.setItem("quillnivo-selection", JSON.stringify(ids));
  }, [ids, docs]);
  useEffect(() => {
    if (!status?.library) return;
    const client = connectLibrary(status.library);
    const { data } = client.onAuthStateChange((event, session) => {
      setAccount(session?.user.email || "");
      if (event === "SIGNED_OUT") {
        library.current?.close();
        drawer.current?.close();
        forgetSession();
        setSaved([]);
        setChosen([]);
        setIds([]);
        setReasoning(null);
        setDocs([]);
        setMessages([]);
        setSections([]);
        setGrids([]);
        setNotice("");
        setError("");
        setQuestion("");
      }
    });
    return () => data.subscription.unsubscribe();
  }, [status]);
  useEffect(() => {
    if (!account) return;
    const links: Record<string, string> = JSON.parse(
      sessionStorage.getItem("quillnivo-saved") || "{}",
    );
    setDocs((items) =>
      items.map((doc) => ({ ...doc, saved_id: links[doc.id] })),
    );
  }, [account]);

  function updateDocs(items: Doc[]) {
    sessionStorage.setItem(
      "quillnivo-saved",
      JSON.stringify(
        Object.fromEntries(
          items.filter((d) => d.saved_id).map((d) => [d.id, d.saved_id]),
        ),
      ),
    );
    setDocs(items);
  }

  async function libraryAction(action: () => Promise<void>) {
    setLibraryBusy(true);
    setNotice("");
    try {
      await action();
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setLibraryBusy(false);
    }
  }

  async function refreshLibrary() {
    setSaved(await api<Doc[]>("/library"));
    setChosen([]);
  }

  function showLibrary() {
    setNotice("");
    setChosen([]);
    drawer.current?.close();
    if (status?.library && !account) {
      window.history.pushState({ fromWorkspace: true }, "", "/login");
      return;
    }
    library.current?.showModal();
    if (account) void libraryAction(refreshLibrary);
  }

  useEffect(() => {
    if (!loginOpen) return;
    if (account) {
      window.history.replaceState(null, "", "/");
      showLibrary();
    }
    return () => signInButton.current?.focus({ preventScroll: true });
  }, [loginOpen, account]);

  async function saveSelection() {
    const response = await api<{ saved: Record<string, string> }>(
      "/library/save",
      { ids },
    );
    updateDocs(
      docs.map((d) => ({ ...d, saved_id: response.saved[d.id] || d.saved_id })),
    );
    await refreshLibrary();
    setNotice("Saved selected files and their chats.");
  }

  async function openSelection() {
    const opened = await api<Doc[]>("/library/open", { ids: chosen });
    updateDocs(
      Array.from(new Map([...docs, ...opened].map((d) => [d.id, d])).values()),
    );
    setIds(opened.map((d) => d.id));
    setTab("Chat");
    setError("");
    library.current?.close();
  }

  async function deleteSaved(doc: Doc) {
    if (
      !(await ask(
        "Delete saved file?",
        doc.name +
          " and its saved chats will be removed permanently. Open copies stay in this tab.",
        "Delete file",
      ))
    )
      return;
    await api("/library/" + doc.id, undefined, "DELETE");
    updateDocs(
      docs.map((d) =>
        d.saved_id === doc.id ? { ...d, saved_id: undefined } : d,
      ),
    );
    await refreshLibrary();
  }

  async function clearWorkspace() {
    if (
      !(await ask(
        "Clear this session?",
        "Temporary documents and chats will be removed from this tab. Saved files stay in your library.",
        "Clear session",
      ))
    )
      return;
    drawer.current?.close();
    try {
      await api("/session", undefined, "DELETE");
      forgetSession();
      updateDocs([]);
      setIds([]);
      setReasoning(null);
      setQuestion("");
      setError("");
      sessionStorage.removeItem("quillnivo-selection");
    } catch (e) {
      setError(errorText(e));
    }
  }

  function toggle(id: string) {
    if (busy) return;
    if (ids.length >= 5 && !ids.includes(id))
      return setError("Select up to five files at once.");
    setError("");
    setIds(ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]);
  }

  async function upload(files: File[]) {
    if (busy || !files.length) return;
    drawer.current?.close();

    if (files.length > 5) return setError("Choose up to five files at a time.");
    setError("");
    const added: Doc[] = [];
    try {
      for (const file of files) {
        if (file.size > 10 * 1024 * 1024)
          throw new Error(file.name + " exceeds 10 MB.");
        if (!/\.(pdf|docx?|txt)$/i.test(file.name))
          throw new Error("Choose PDF, Word or TXT files.");
        setBusy("Reading " + file.name + "…");
        const form = new FormData();
        form.append("file", file);
        let row: Doc;
        try {
          row = await api<Doc>("/documents", form);
        } catch (e) {
          if (!errorText(e).includes("valid password")) throw e;
          const password = await ask("Unlock PDF", file.name, "Unlock", true);
          if (!password) break;
          form.set("password", password);
          row = await api<Doc>("/documents", form);
        }
        added.push(row);
      }
    } catch (e) {
      setError(errorText(e));
    } finally {
      if (added.length) {
        setDocs((old) =>
          Array.from(
            new Map([...added, ...old].map((d) => [d.id, d])).values(),
          ),
        );
        setIds((old) =>
          Array.from(new Set([...added.map((d) => d.id), ...old])).slice(0, 5),
        );
        setTab("Chat");
      }
      setBusy("");
    }
  }

  async function remove(doc: Doc) {
    if (
      !(await ask(
        "Remove document?",
        doc.name +
          " and its chats will be removed from this session. Any saved copies stay in your library.",
        "Remove",
      ))
    )
      return;
    try {
      await api("/documents/" + doc.id, undefined, "DELETE");
      setIds(ids.filter((id) => id !== doc.id));
      updateDocs(docs.filter((d) => d.id !== doc.id));
    } catch (e) {
      setError(errorText(e));
    }
  }
  function chooseMode(next: Mode) {
    setMode(next);
    setError("");
    if (active) entry.current?.focus();
  }

  async function submit(action: Mode = mode, prompt = question) {
    if (busy || loading || !status) return;
    if (!active) {
      input.current?.click();
      return;
    }
    if (action === "ask" && !prompt.trim()) {
      entry.current?.focus();
      return;
    }
    if (action === "compare" && ids.length < 2)
      return setError("Select at least two documents to compare.");
    const label =
      action === "ask"
        ? ""
        : action === "summary"
          ? "Summarize documents"
          : "Compare documents";
    const title = [label, prompt.trim()].filter(Boolean).join(" · ");
    follow.current = true;
    setBusy("Reviewing sources…");
    setPending(title);
    setError("");
    setQuestion("");
    try {
      const reply = await api<Result>("/analyze", {
        ids,
        mode: action,
        reasoning: status.ai
          ? (reasoning ?? defaultReasoning(action, ids.length))
          : undefined,
        question: prompt,
      });
      const item = { ...reply, question: title };
      setFresh(item);
      setMessages((prev) => [...prev, item]);
      setPending("");
      if (account && selected.every((d) => d.saved_id)) {
        try {
          await api("/library/save", { ids });
        } catch (e) {
          setError(
            "Chat kept in this tab. Library sync failed. " + errorText(e),
          );
        }
      }
    } catch (e) {
      setError(errorText(e));
      setQuestion(prompt);
    } finally {
      setBusy("");
      setPending("");
    }
  }

  const filePanel = (mobile: boolean) => (
    <>
      <div className="identity">
        <span className="brand">
          <span className="mark" />
          Quillnivo
        </span>
        <button
          className="icon"
          title={mobile ? "Close documents" : "Collapse sidebar"}
          aria-label={mobile ? "Close documents" : "Collapse sidebar"}
          onClick={() =>
            mobile ? drawer.current?.close() : setCollapsed(true)
          }
        >
          {mobile ? <X /> : <PanelLeftClose />}
        </button>
      </div>
      <button
        className="add"
        disabled={!!busy}
        onClick={() => input.current?.click()}
        title="Add files (Ctrl or ⌘ + O)"
        aria-keyshortcuts="Control+O Meta+O"
      >
        <Plus size={19} /> Add documents
      </button>
      <div className="sidehead">
        <Files size={17} />
        Documents<small>{docs.length}</small>
      </div>
      <div className="list">
        {!docs.length && (
          <div className="empty">
            <div className="folder" aria-hidden="true">
              <i />
              <i />
              <i />
            </div>
            <strong>No documents yet</strong>
            <span>Uploaded files will appear here.</span>
          </div>
        )}
        {docs.map((d) => {
          const ext = d.name.split(".").pop()?.toLowerCase();
          const checked = ids.includes(d.id);
          return (
            <div key={d.id} className={"doc " + (checked ? "selected" : "")}>
              <button
                disabled={!!busy}
                onClick={() => toggle(d.id)}
                aria-pressed={checked}
              >
                <span className={"fileIcon " + ext}>
                  <FileText size={19} />
                </span>
                <span className="info">
                  <strong title={d.name}>{d.name}</strong>
                  <span>
                    {d.saved_id ? "Saved · " : ""}
                    {d.table_count} {d.table_count === 1 ? "table" : "tables"}
                    {d.ocr_pages > 0 && " · OCR " + d.ocr_pages}
                  </span>
                </span>
                <span className="check">{checked && <Check size={13} />}</span>
              </button>
              <button
                className="icon remove"
                disabled={!!busy}
                onClick={() => remove(d)}
                aria-label={"Delete " + d.name}
                title="Remove from session"
              >
                <Trash2 />
              </button>
            </div>
          );
        })}
      </div>
      {!!docs.length && (
        <div className="sessionActions">
          {status?.library && (
            <button disabled={!active || !!busy} onClick={showLibrary}>
              <BookmarkPlus size={16} />
              Save to Library
            </button>
          )}
          <button disabled={!!busy} onClick={clearWorkspace}>
            <Trash2 size={15} />
            Clear session
          </button>
        </div>
      )}
      <div className="sidefoot">
        <span>
          <ShieldCheck size={19} />
        </span>
        <div>
          <strong>{account ? "Temporary session" : "Guest session"}</strong>
          <small>Expires after 1 hour of inactivity</small>
        </div>
      </div>
      {mobile && (
        <button className="wide" onClick={() => drawer.current?.close()}>
          Done · {ids.length} selected
        </button>
      )}
    </>
  );

  return (
    <>
      {loginOpen && <LoginPage config={status?.library} ready={hydrated} />}
      <div
        inert={loginOpen}
        className={"shell" + (collapsed ? " folded" : "")}
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes("Files")) {
            e.preventDefault();
            setDrag(true);
          }
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node))
            setDrag(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          if (!document.querySelector("dialog[open]"))
            void upload(Array.from(e.dataTransfer.files));
        }}
      >
        <input
          hidden
          ref={input}
          type="file"
          multiple
          accept=".pdf,.doc,.docx,.txt"
          onChange={(e) => {
            void upload(Array.from(e.target.files || []));
            e.target.value = "";
          }}
        />
        <a className="skip" href="#workspace">
          Skip to workspace
        </a>
        <aside aria-label="Session documents" inert={collapsed}>
          {filePanel(false)}
        </aside>
        <dialog ref={drawer} className="drawer" aria-label="Documents">
          {filePanel(true)}
        </dialog>
        <main id="workspace">
          <header>
            {collapsed && (
              <button
                className="icon expand"
                onClick={() => setCollapsed(false)}
                aria-label="Expand sidebar"
                title="Expand sidebar"
              >
                <PanelLeftOpen />
              </button>
            )}
            <button
              className="mobileBrand"
              aria-label="Quillnivo, open documents"
              onClick={() => drawer.current?.showModal()}
            >
              <Menu size={20} />
              <span className="brand">
                <span className="mark" />
                Quillnivo
              </span>
            </button>
            <nav aria-label="Workspace">
              {tabs.map(([name, Icon]) => (
                <button
                  disabled={!!busy}
                  aria-pressed={tab === name}
                  key={name}
                  onClick={() => {
                    setTab(name);
                    setError("");
                  }}
                >
                  <Icon size={17} />
                  {name}
                </button>
              ))}
            </nav>
            <div className="tools">
              <span className={"status " + (status ? "online" : "")}>
                <b />
                {!status
                  ? hydrated
                    ? "API offline"
                    : "Connecting"
                  : local
                    ? "Local excerpts"
                    : "Workers AI"}
              </span>
              <button
                ref={signInButton}
                className={
                  status?.library && !account ? "signInButton" : "libraryButton"
                }
                disabled={!!busy}
                onClick={showLibrary}
                aria-label={status?.library && !account ? "Sign in" : "Library"}
              >
                {status?.library && !account ? (
                  <>
                    <LogIn size={16} />
                    Sign in
                  </>
                ) : (
                  <>
                    <Library size={17} /> <span>Library</span>
                  </>
                )}
              </button>
              <button
                className="icon"
                aria-label="Help"
                title="Help"
                onClick={() => help.current?.showModal()}
              >
                <CircleHelp />
              </button>
            </div>
            <button
              className="mobileFiles"
              onClick={() => drawer.current?.showModal()}
              aria-label={ids.length + " selected, select documents"}
            >
              <Files size={17} /> {ids.length} selected
            </button>
          </header>
          {error && (
            <div className="alert" role="alert">
              {error}
              <button
                className="icon"
                onClick={() => setError("")}
                aria-label="Dismiss"
              >
                <X />
              </button>
            </div>
          )}
          <div className="viewport">
            <div
              className="scroll"
              ref={scroll}
              tabIndex={0}
              aria-label={tab + " content"}
              onScroll={checkScroll}
              onWheel={(e) => {
                if (e.deltaY < 0) follow.current = false;
              }}
              onTouchStart={() => {
                follow.current = false;
              }}
              onKeyDown={(e) => {
                if (["PageUp", "Home", "ArrowUp"].includes(e.key))
                  follow.current = false;
              }}
            >
              {!active ? (
                <section className="hero">
                  <Aurora />
                  <h1>
                    {docs.length
                      ? "Select your documents"
                      : tab === "Text"
                        ? "Read your "
                        : tab === "Tables"
                          ? "Explore your "
                          : "Chat with your "}
                    {!docs.length && (
                      <span>{tab === "Tables" ? "tables" : "documents"}</span>
                    )}
                  </h1>
                  <p>
                    {docs.length
                      ? "Select files in Documents to get started."
                      : tab === "Text"
                        ? "Review text and links with page references."
                        : tab === "Tables"
                          ? "Find and explore tables in your PDF or Word files."
                          : "Ask questions, get summaries, and compare files with cited sources."}
                  </p>
                  <button
                    className="drop"
                    disabled={!!busy}
                    onClick={() => input.current?.click()}
                  >
                    <span className="cloud">
                      {busy ? (
                        <LoaderCircle className="spin" size={25} />
                      ) : (
                        <CloudUpload size={27} />
                      )}
                    </span>
                    <strong>
                      {busy || (
                        <>
                          Drop files here or <em>browse files</em>
                        </>
                      )}
                    </strong>
                    <span className="formats">
                      PDF, DOCX, DOC, TXT <i /> 10 MB per file
                    </span>
                  </button>
                </section>
              ) : loading ? (
                <div className="loader" role="status">
                  <LoaderCircle className="spin" />
                  Loading {tab.toLowerCase()}…
                </div>
              ) : tab === "Text" ? (
                <section className="sheet reader" key="text">
                  <h1>Extracted text</h1>
                  {sections.map((s, i) => (
                    <article key={i}>
                      <h2>
                        <FileText size={16} />
                        {s.location}
                      </h2>
                      <SourceText section={s} />
                    </article>
                  ))}
                </section>
              ) : tab === "Tables" ? (
                <section className="sheet reader" key="tables">
                  <h1>Tables</h1>
                  {!grids.length && (
                    <div className="zero">
                      <Table2 size={30} />
                      <p>No tables detected in this selection.</p>
                      <button
                        className="outline"
                        onClick={() => setTab("Text")}
                      >
                        View extracted text
                      </button>
                    </div>
                  )}
                  {grids.map((g, i) => (
                    <article key={i}>
                      <h2>
                        <Table2 size={16} />
                        {g.name} · {g.location}
                      </h2>
                      <div className="grid" tabIndex={0}>
                        <table aria-label={g.name + " " + g.location}>
                          <tbody>
                            {g.rows.map((r, j) => (
                              <tr key={j}>
                                {r.map((v, k) =>
                                  j ? (
                                    <td key={k}>{v}</td>
                                  ) : (
                                    <th key={k}>{v}</th>
                                  ),
                                )}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </article>
                  ))}
                </section>
              ) : !messages.length && !pending ? (
                <section className="intro">
                  <span className="welcomeIcon">
                    <Sparkles size={29} />
                  </span>
                  <div className="fileBadge">
                    <Check size={14} />
                    {selected.length === 1
                      ? selected[0].name
                      : selected.length + " documents selected"}
                  </div>
                  <h1>What would you like to know?</h1>
                  <p>
                    {local
                      ? "Search for keywords or explore key passages with sources."
                      : ids.length > 1
                        ? "Compare the files or ask which one best meets a specific requirement."
                        : "Ask about your file and check the cited passages."}
                  </p>
                  <div className="starters">
                    <button
                      disabled={!!busy}
                      onClick={() => void submit("summary", "")}
                    >
                      <Sparkles />
                      Summarize {ids.length > 1 ? "files" : "file"}
                    </button>
                    {ids.length > 1 && (
                      <button
                        disabled={!!busy}
                        onClick={() => void submit("compare", "")}
                      >
                        <Columns2 />
                        Compare files
                      </button>
                    )}
                    <button onClick={() => setTab("Text")}>
                      <FileSearch />
                      Read text
                    </button>
                    {selected.some((d) => d.table_count > 0) && (
                      <button onClick={() => setTab("Tables")}>
                        <Table2 />
                        View tables
                      </button>
                    )}
                  </div>
                </section>
              ) : (
                <section
                  className="sheet conversation"
                  aria-label="Conversation"
                  role="log"
                  aria-live="polite"
                  aria-relevant="additions"
                >
                  <h1 className="srOnly">Document chat</h1>
                  {messages.map((m, i) => (
                    <Response key={i} item={m} fresh={fresh === m} />
                  ))}
                  {pending && <Thinking question={pending} />}
                </section>
              )}
            </div>
            {jump && tab === "Chat" && !!messages.length && (
              <button
                className="latest"
                aria-label="Jump to latest"
                title="Jump to latest"
                onClick={() => {
                  follow.current = true;
                  const el = scroll.current;
                  if (el)
                    el.scrollTo({ top: el.scrollHeight, behavior: motion() });
                }}
              >
                <ArrowDown size={18} />
              </button>
            )}
          </div>
          {busy && !pending && (
            <div className="progress" role="status">
              <LoaderCircle size={16} className="spin" />
              {busy}
            </div>
          )}
          {tab === "Chat" && (
            <footer>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  void submit();
                }}
              >
                {active && status?.ai && (
                  <div className="reasoningRow">
                    <div
                      role="group"
                      aria-label="Reasoning mode"
                      className="reasoningOptions"
                    >
                      {reasoningOptions.map(([key, label, description]) => (
                        <button
                          key={key}
                          type="button"
                          disabled={!!busy}
                          aria-pressed={answerMode === key}
                          title={description}
                          onClick={() => {
                            setReasoning(key);
                            setError("");
                          }}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    <span className="reasoningHint" aria-live="polite">
                      {modeHint}
                    </span>
                  </div>
                )}
                <textarea
                  ref={entry}
                  rows={1}
                  aria-label="Message Quillnivo"
                  readOnly={!!busy}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  maxLength={2000}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      void submit();
                    }
                  }}
                  placeholder={
                    local
                      ? "Enter keywords to find matching passages…"
                      : answerMode === "advisory"
                        ? "What could be improved? Add a goal or context…"
                        : answerMode === "analytical" &&
                            ids.length > 1 &&
                            mode !== "summary"
                          ? "Which file shows stronger evidence, and why?"
                          : mode === "ask"
                            ? "Ask anything about your documents…"
                            : mode === "summary"
                              ? "Summarize everything or enter a focus…"
                              : "Compare everything or enter a focus…"
                  }
                />
                <div className="toolbar">
                  <button
                    type="button"
                    className="icon attach"
                    disabled={!!busy}
                    title="Attach files"
                    aria-label="Attach files"
                    onClick={() => input.current?.click()}
                  >
                    <Paperclip />
                  </button>
                  <div className="actions">
                    {actions.map(([key, Icon, title, desc]) => (
                      <button
                        type="button"
                        key={key}
                        disabled={!!busy}
                        aria-pressed={mode === key}
                        onClick={() => chooseMode(key)}
                        title={desc}
                      >
                        <Icon size={16} />
                        {title}
                      </button>
                    ))}
                  </div>
                  <button
                    className="send"
                    aria-label="Send"
                    title={!active ? "Choose files to start" : "Send"}
                    disabled={!!busy || !status || loading}
                  >
                    {busy ? (
                      <LoaderCircle className="spin" size={20} />
                    ) : (
                      <ArrowUp size={21} strokeWidth={2.4} />
                    )}
                  </button>
                </div>
              </form>
            </footer>
          )}
        </main>
        {drag && (
          <div className="drag">
            <CloudUpload size={44} />
            Drop your documents here
          </div>
        )}
        <dialog
          ref={confirmation}
          className="confirm"
          aria-labelledby="confirm-heading"
          onCancel={(e) => {
            e.preventDefault();
            finish("");
          }}
        >
          {modal && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                finish(
                  modal.password
                    ? String(new FormData(e.currentTarget).get("password"))
                    : "yes",
                );
              }}
            >
              <span className="dialogIcon">
                {modal.password ? <LockKeyhole /> : <Trash2 />}
              </span>
              <h2 id="confirm-heading">{modal.title}</h2>
              <p>{modal.detail}</p>
              {modal.password && (
                <label>
                  PDF password
                  <input name="password" type="password" autoFocus required />
                </label>
              )}
              <div className="choice">
                <button
                  type="button"
                  className="outline"
                  onClick={() => finish("")}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className={modal.password ? "wide" : "destructive"}
                >
                  {modal.action}
                </button>
              </div>
            </form>
          )}
        </dialog>
        <dialog
          ref={library}
          aria-label="My library"
          className="library"
          onCancel={(e) => {
            if (libraryBusy) e.preventDefault();
          }}
        >
          <button
            className="icon close"
            disabled={libraryBusy}
            aria-label="Close library"
            onClick={() => library.current?.close()}
          >
            <X size={18} />
          </button>
          <h2>My library</h2>
          {!status?.library ? (
            <>
              <p>
                Your files are available in this session. Permanent storage is
                currently offline.
              </p>
              <p>
                Files and chat history are temporary. They expire after one hour
                of inactivity.
              </p>
            </>
          ) : (
            account && (
              <>
                <div className="account">
                  <span>{account}</span>
                  <button
                    disabled={libraryBusy}
                    onClick={() =>
                      void libraryAction(async () => {
                        if (
                          !(await ask(
                            "Sign out?",
                            "This also clears temporary files in this tab.",
                            "Sign out",
                          ))
                        )
                          return;
                        // Start cleanup while the workspace still has a valid session.
                        const cleanup = api(
                          "/session",
                          undefined,
                          "DELETE",
                        ).catch(() => {});
                        const { error } = await connectLibrary(
                          status.library!,
                        ).signOut({ scope: "local" });
                        await cleanup;
                        if (error)
                          setError(
                            "Could not confirm server sign-out. Check your connection.",
                          );
                        library.current?.close();
                      })
                    }
                  >
                    <LogOut size={14} />
                    Sign out
                  </button>
                </div>
                {active && (
                  <button
                    disabled={libraryBusy}
                    className="wide"
                    onClick={() => void libraryAction(saveSelection)}
                  >
                    <BookmarkPlus size={16} />
                    Save selection and chats ({ids.length})
                  </button>
                )}
                <p>
                  New chats sync when every selected file is saved. Open the
                  same selection to restore its conversation.
                </p>
                {!saved.length ? (
                  <p>No saved documents yet.</p>
                ) : (
                  saved.map((doc) => (
                    <div key={doc.id} className="savedRow">
                      <label>
                        <input
                          type="checkbox"
                          checked={chosen.includes(doc.id)}
                          disabled={
                            libraryBusy ||
                            (chosen.length >= 5 && !chosen.includes(doc.id))
                          }
                          onChange={(e) =>
                            setChosen(
                              e.target.checked
                                ? [...chosen, doc.id]
                                : chosen.filter((id) => id !== doc.id),
                            )
                          }
                        />
                        {doc.name}
                      </label>
                      <button
                        className="icon"
                        aria-label={"Delete saved " + doc.name}
                        disabled={libraryBusy}
                        onClick={() =>
                          void libraryAction(() => deleteSaved(doc))
                        }
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>
                  ))
                )}
                {!!saved.length && (
                  <button
                    className="wide"
                    disabled={!chosen.length || libraryBusy}
                    onClick={() => void libraryAction(openSelection)}
                  >
                    Open selected
                  </button>
                )}
              </>
            )
          )}
          {(notice || libraryBusy) && (
            <div className="notice" aria-live="polite">
              {libraryBusy ? "Working…" : notice}
            </div>
          )}
        </dialog>
        <dialog ref={help} aria-label="Using Quillnivo">
          <button
            className="icon close"
            aria-label="Close"
            onClick={() => help.current?.close()}
          >
            <X size={18} />
          </button>
          <h2>Using Quillnivo</h2>
          {status?.ai && (
            <p>
              Factual sticks to the files. Analytical weighs evidence and
              explains differences. Advisory adds a separate Suggestions section
              that can use general knowledge. Multi-file questions and
              comparisons start in Analytical mode. Choose a mode to override
              the default until you reload or clear your session.
            </p>
          )}
          <p>
            Press Ctrl or ⌘ + O to add files. Use Enter to send and Shift +
            Enter for a new line. Select a citation to read the original
            passage.
          </p>
          {local && (
            <p>
              Local excerpts show keyword matches and key passages directly from
              your documents.
            </p>
          )}
          <p>
            Choose up to five files. Review text or extracted tables, including
            page references for PDFs. Scanned pages use English OCR by default.
          </p>
          <p>
            When cloud AI is enabled, selected text and questions go to
            Cloudflare. Leave the focus blank for a full summary or comparison.
          </p>
          <p>
            Temporary workspaces expire after one hour of inactivity. Closing
            the tab discards access. Clear session removes temporary data
            immediately.
          </p>
          <p>
            Sign in to save files in your library and reopen them with their
            chats. Further chats sync when all selected documents have been
            saved.
          </p>
        </dialog>
      </div>
    </>
  );
}
