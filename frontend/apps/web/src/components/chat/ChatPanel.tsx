"use client";

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import {
  api,
  applyEvent,
  errorMessage,
  isGenerating,
  modelLabel,
  sourcePlace,
  streamMessage,
  toView,
  usePollChat,
  useCreateChatMutation,
  useCreateWorkspaceChatMutation,
  useGetGroupEmbeddingsQuery,
  useGetChatQuery,
  useStopAnswerMutation,
  type AgentOut,
  type ChatMessageView,
  type ChatSource,
  useWorkspace,
} from "@inhouse/api-client";
import { useAppDispatch } from "@inhouse/store";
import { useLimitHandler } from "@/lib/tenant";
import { Icon, Notice } from "../ui";
import { AnswerText, SourceBadge } from "./AnswerText";
import { GroupPicker } from "./GroupPicker";
import { ModelPicker } from "./ModelPicker";

/** In place of a folder id: the chat searches every folder its user may read. */
export const ALL_FOLDERS = "all";

/** The source shown in the side panel: message position plus the source's number. */
type OpenSource = { message: number; index: number };

function SourceList({
  sources,
  openIndex,
  onOpen,
}: {
  sources: ChatSource[];
  openIndex: number | null;
  onOpen: (index: number) => void;
}) {
  if (sources.length === 0) return null;
  return (
    <div className="flex flex-col gap-0.5">
      <p className="pb-1 text-[13px] text-on-surface-variant">Sources</p>
      {sources.map((s) => {
        const active = openIndex === s.index;
        return (
          <button
            key={s.index}
            type="button"
            onClick={() => onOpen(s.index)}
            aria-pressed={active}
            className={`flex min-h-11 items-center gap-2.5 rounded-lg px-2.5 text-left transition-colors ${
              active ? "bg-primary-fixed/45" : "hover:bg-surface-container"
            }`}
          >
            <SourceBadge n={s.index} active={active} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{s.filename}</span>
              {sourcePlace(s) && (
                <span className="block truncate text-sm text-on-surface-variant">
                  {sourcePlace(s)}
                </span>
              )}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** The cited excerpt, set on a page-like card. Beside the chat on wide screens, a sheet otherwise. */
function SourcePanel({
  source,
  groupId,
  onClose,
}: {
  source: ChatSource;
  groupId: string;
  onClose: () => void;
}) {
  const closeButton = useRef<HTMLButtonElement>(null);
  // Move focus into the panel when a different source opens (not on every streamed update).
  useEffect(() => {
    closeButton.current?.focus();
  }, [source.index, source.document_id]);
  useEffect(() => {
    const esc = (e: globalThis.KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);

  return (
    <>
      <div
        aria-hidden
        onClick={onClose}
        className="fixed inset-0 z-40 bg-on-surface/25 xl:hidden"
      />
      <aside
        aria-label="Source preview"
        className="fixed inset-y-0 right-0 z-50 flex w-[min(380px,100%)] flex-col gap-5 overflow-y-auto border-l border-outline-variant bg-surface-container-lowest px-6 pt-6 pb-8 shadow-card xl:static xl:z-auto xl:w-[360px] xl:shrink-0 xl:shadow-none"
      >
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-base leading-snug font-semibold">{source.filename}</h2>
            {sourcePlace(source) && (
              <p className="text-sm text-on-surface-variant">{sourcePlace(source)}</p>
            )}
          </div>
          <button
            ref={closeButton}
            type="button"
            onClick={onClose}
            aria-label="Close source"
            className="flex size-9 shrink-0 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container"
          >
            <Icon name="close" className="!text-xl" />
          </button>
        </div>
        <div className="rounded-md bg-surface-container-lowest px-6 pt-7 pb-8 text-sm leading-[1.65] shadow-[0_1px_3px_rgba(60,30,20,0.16),0_8px_28px_rgba(60,30,20,0.08)]">
          <p className="mb-3 text-[13px] text-on-surface-variant">Excerpt used in the answer</p>
          <p>
            <mark className="rounded-sm bg-primary-fixed px-[3px] py-0.5 text-on-surface [box-decoration-break:clone]">
              {source.snippet.trim()}
            </mark>
            <span className="text-on-surface-variant"> …</span>
          </p>
        </div>
        <Link
          href={groupId === ALL_FOLDERS ? "/library" : `/library?group=${groupId}`}
          className="flex min-h-10 items-center self-start rounded-lg border border-outline-variant px-3.5 text-sm font-medium text-on-surface hover:bg-surface-container"
        >
          Open in library
        </Link>
      </aside>
    </>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      aria-label={done ? "Copied" : "Copy answer"}
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        });
      }}
      className="flex size-8 items-center justify-center rounded-md text-on-surface-variant hover:bg-surface-container hover:text-primary"
    >
      <Icon name={done ? "check" : "content_copy"} className="!text-base" />
    </button>
  );
}

const EXAMPLES = [
  "Summarize the main points",
  "What are the key terms?",
  "Create a short study outline",
];

/** Shown from sending until the answer is complete. */
function Thinking() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-2 text-on-surface-variant"
    >
      <Icon name="progress_activity" className="animate-spin" />
      <span>Thinking…</span>
    </div>
  );
}

/** The message box: text, folder, model and send (or stop while an answer is written). */
function Composer({
  textarea,
  input,
  setInput,
  onSubmit,
  onKey,
  onStop,
  working,
  blocked,
  large,
  notice,
  groupPicker,
  modelPicker,
}: {
  textarea: RefObject<HTMLTextAreaElement | null>;
  input: string;
  setInput: (v: string) => void;
  onSubmit: (e: FormEvent) => void;
  onKey: (e: KeyboardEvent<HTMLTextAreaElement>) => void;
  onStop: () => void;
  working: boolean;
  blocked: boolean;
  large: boolean;
  notice: ReactNode;
  groupPicker: ReactNode;
  modelPicker: ReactNode;
}) {
  return (
    <form
      method="post"
      onSubmit={onSubmit}
      className="flex w-full flex-col rounded-xl border border-outline-variant bg-surface-container-lowest shadow-[0_6px_24px_rgba(60,30,20,0.07)] transition-shadow focus-within:border-outline focus-within:shadow-[0_6px_24px_rgba(60,30,20,0.07),0_0_0_3px_var(--color-primary-fixed)]"
    >
      <textarea
        ref={textarea}
        aria-label={large ? "Your question" : "Follow-up question"}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={onKey}
        rows={large ? 3 : 1}
        disabled={blocked}
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        placeholder={large ? "Ask a question…" : "Ask a follow-up…"}
        className={`w-full resize-none bg-transparent px-[18px] text-base outline-none placeholder:text-on-surface-variant focus-visible:outline-none disabled:opacity-50 ${
          large ? "min-h-[88px] pt-4 pb-1" : "pt-3.5 pb-0.5"
        }`}
      />
      {notice}
      <div className="flex flex-wrap items-center gap-1 px-2.5 pt-1.5 pb-2.5">
        {groupPicker}
        {modelPicker}
        {working ? (
          <button
            type="button"
            onClick={onStop}
            aria-label="Stop the answer"
            className="ml-auto flex size-10 items-center justify-center rounded-lg bg-surface-container-high text-primary hover:bg-surface-container-highest"
          >
            <Icon name="stop" className="!text-xl" />
          </button>
        ) : (
          <button
            type="submit"
            aria-label="Send question"
            disabled={!input.trim() || blocked}
            className="ml-auto flex size-10 items-center justify-center rounded-lg bg-primary text-on-primary transition-colors hover:bg-primary-container disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Icon name="arrow_upward" className="!text-xl" />
          </button>
        )}
      </div>
    </form>
  );
}

export function ChatPanel({
  groups,
  groupId,
  onGroupChange,
  initialChatId,
  agents,
  agentId,
  onAgentChange,
  onChatCreated,
}: {
  groups: { id: string; name: string }[];
  groupId: string;
  onGroupChange: (id: string) => void;
  /** null = a new chat that is created when the first message is sent. */
  initialChatId: string | null;
  agents: AgentOut[];
  agentId: string | null;
  onAgentChange: (id: string) => void;
  onChatCreated: (id: string) => void;
}) {
  const dispatch = useAppDispatch();
  const [createChat] = useCreateChatMutation();
  const [createWorkspaceChat] = useCreateWorkspaceChatMutation();
  const all = groupId === ALL_FOLDERS;
  const [stopAnswer] = useStopAnswerMutation();
  const limit = useLimitHandler();
  const chatId = useRef<string | null>(initialChatId);
  const { data: detail } = useGetChatQuery(
    { chatId: initialChatId ?? "" },
    { skip: !initialChatId, refetchOnMountOrArgChange: true },
  );
  const [messages, setMessages] = useState<ChatMessageView[]>([]);
  const [loaded, setLoaded] = useState(!initialChatId);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  // The server keeps writing an answer after the page is closed or the connection drops.
  const [polling, setPolling] = useState(false);
  const working = busy || polling;
  const abort = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const { org } = useWorkspace();
  const [poll, setPoll] = useState(0);
  const { data: emb } = useGetGroupEmbeddingsQuery(
    { groupId },
    { pollingInterval: poll, skip: all },
  );
  const blocked = emb?.can_chat === false;
  const buildingModel = emb?.models.find((m) => m.status === "building");
  const wantedPoll = buildingModel ? 3000 : 0;
  if (wantedPoll !== poll) setPoll(wantedPoll);
  const savedAgent = agents.find((a) => a.id === detail?.agent_id);
  const nearBottom = useRef(true);
  const [showJump, setShowJump] = useState(false);
  const [openSource, setOpenSource] = useState<OpenSource | null>(null);
  const shownSource =
    openSource && messages[openSource.message]?.sources.find((s) => s.index === openSource.index);
  const closeSource = useCallback(() => setOpenSource(null), []);

  useEffect(() => {
    if (detail && !loaded) {
      setMessages(detail.messages.map(toView));
      setLoaded(true);
      if (isGenerating(detail)) setPolling(true); // came back while it is still being written
    }
  }, [detail, loaded]);
  usePollChat(
    chatId.current,
    polling,
    async (id) => {
      const sub = dispatch(api.endpoints.getChat.initiate({ chatId: id }, { forceRefetch: true }));
      try {
        return await sub.unwrap();
      } finally {
        sub.unsubscribe();
      }
    },
    (chat) => {
      setMessages(chat.messages.map(toView));
      if (!isGenerating(chat)) {
        setPolling(false);
        dispatch(api.util.invalidateTags(["Chats"]));
      }
    },
    () => {
      setPolling(false);
      patchLast((m) => ({ ...m, pending: false, error: "The connection was lost." }));
    },
  );
  useEffect(() => {
    const el = scroller.current;
    if (el && nearBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);
  // Grow the input with its text, up to about 6 rows.
  useLayoutEffect(() => {
    const t = textarea.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = `${Math.min(t.scrollHeight, 168)}px`;
  }, [input]);
  function onScroll() {
    const el = scroller.current;
    if (!el) return;
    nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    setShowJump(!nearBottom.current);
  }
  function jump() {
    const el = scroller.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }
  useEffect(() => () => abort.current?.abort(), []);

  function patchLast(fn: (m: ChatMessageView) => ChatMessageView) {
    setMessages((all) => [...all.slice(0, -1), fn(all[all.length - 1])]);
  }

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const question = input.trim();
    if (!question || working || blocked) return;
    setInput("");
    nearBottom.current = true; // sending your own message follows the answer
    setBusy(true);
    setMessages((all) => [
      ...all,
      { role: "user", text: question, sources: [] },
      { role: "assistant", text: "", sources: [], pending: true },
    ]);
    abort.current = new AbortController();
    let received = false; // the server accepted the message
    let follow = false; // the stream broke, but the server is still writing
    try {
      if (!chatId.current) {
        const chatCreate = { agent_id: agentId };
        const r = all
          ? await createWorkspaceChat({ orgId: org?.id ?? "", chatCreate })
          : await createChat({ groupId, chatCreate });
        if ("error" in r) {
          limit(r.error);
          patchLast((m) => ({ ...m, error: errorMessage(r.error) }));
          return;
        }
        chatId.current = r.data.id;
        onChatCreated(r.data.id);
      }
      await streamMessage(
        chatId.current,
        { message: question, agent_id: agentId },
        (ev) => {
          received = true;
          patchLast((m) => applyEvent(m, ev));
        },
        { signal: abort.current.signal },
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      if (received) follow = true;
      else patchLast((m) => ({ ...m, error: "The connection was lost. Please try again." }));
    } finally {
      if (follow) setPolling(true);
      else patchLast((m) => ({ ...m, pending: false }));
      setBusy(false);
      dispatch(api.util.invalidateTags(["Chats"])); // new title and order in the list
    }
  }

  async function stop() {
    abort.current?.abort();
    if (chatId.current) await stopAnswer({ chatId: chatId.current });
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) void send(e);
  }

  const isNew = loaded && messages.length === 0;
  const notices = (
    <>
      {blocked && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-warning bg-warning-container p-4 text-sm text-on-warning-container">
          <Icon name="warning" />
          <span className="min-w-0 flex-1">
            {"This folder has no search model that is ready yet. "}
            {org?.role === "admin"
              ? "Check the folder's search models in the library."
              : "Ask your admin to check the folder's search models."}
          </span>
          {org?.role === "admin" && (
            <Link
              href={`/library?group=${groupId}`}
              className="font-bold underline hover:no-underline"
            >
              Open library
            </Link>
          )}
        </div>
      )}
      {!blocked && buildingModel && (
        <p className="text-sm text-on-surface-variant">
          {buildingModel.model} is still indexing ({buildingModel.indexed} of {buildingModel.total}
          ). Answers use the models that are ready.
        </p>
      )}
    </>
  );
  const composer = (
    <Composer
      textarea={textarea}
      input={input}
      setInput={setInput}
      onSubmit={send}
      onKey={onKey}
      onStop={() => void stop()}
      working={working}
      blocked={blocked}
      large={isNew}
      notice={
        savedAgent?.egress_blocked && agentId !== savedAgent.id ? (
          <p className="px-[18px] pt-1 text-xs text-on-surface-variant">
            This chat used {modelLabel(savedAgent)}, which your company policy blocks. Using the
            built-in model instead.
          </p>
        ) : null
      }
      groupPicker={
        <GroupPicker
          groups={
            groups.length > 1
              ? [{ id: ALL_FOLDERS, name: "Everything I can read" }, ...groups]
              : groups
          }
          value={groupId}
          onChange={onGroupChange}
          locked={messages.length > 0 || working}
        />
      }
      modelPicker={
        <ModelPicker agents={agents} value={agentId} onChange={onAgentChange} disabled={working} />
      }
    />
  );

  return (
    <div className="flex min-h-0 flex-1">
      <div className="relative flex min-w-0 flex-1 flex-col">
        <div
          ref={scroller}
          onScroll={onScroll}
          role="log"
          aria-live="polite"
          aria-label="Conversation"
          className="min-h-0 flex-1 overflow-y-auto px-4 sm:px-8"
        >
          {!loaded && <p className="py-8 text-center text-on-surface-variant">Loading…</p>}

          {isNew && (
            <div className="mx-auto flex min-h-full w-full max-w-[680px] flex-col justify-center gap-7 py-12 [@media(max-height:720px)]:py-4">
              <div className="flex flex-col gap-2">
                <h2 className="text-[clamp(1.75rem,1.4rem+1vw,2.125rem)] leading-tight font-semibold tracking-[-0.02em]">
                  Ask your documents
                </h2>
                <p className="text-base text-on-surface-variant">
                  Every answer shows the file and page it came from.
                </p>
              </div>
              {notices}
              {composer}
              <div className="flex flex-col">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => {
                      setInput(ex);
                      textarea.current?.focus();
                    }}
                    className="flex min-h-[46px] items-center justify-between gap-4 rounded-lg px-3 text-left transition-colors hover:bg-surface-container-low"
                  >
                    {ex}
                    <Icon name="north_east" className="!text-lg text-on-surface-variant" />
                  </button>
                ))}
              </div>
            </div>
          )}

          {loaded && messages.length > 0 && (
            <div className="mx-auto flex w-full max-w-[640px] flex-col gap-7 pt-8 pb-6">
              {notices}
              {messages.map((m, i) =>
                m.role === "user" ? (
                  <p
                    key={i}
                    className="max-w-[85%] self-end rounded-[14px] bg-surface-container px-4 py-2.5 text-base whitespace-pre-wrap"
                  >
                    {m.text}
                  </p>
                ) : (
                  <div key={i} className="flex flex-col gap-4">
                    {m.text && (
                      <AnswerText
                        text={m.text}
                        sources={m.sources}
                        openIndex={openSource?.message === i ? openSource.index : null}
                        onOpen={(index) => setOpenSource({ message: i, index })}
                      />
                    )}
                    {m.pending && <Thinking />}
                    {m.notice && <p className="text-sm text-on-surface-variant">{m.notice}</p>}
                    {m.error && <Notice tone="error">{m.error}</Notice>}
                    <SourceList
                      sources={m.sources}
                      openIndex={openSource?.message === i ? openSource.index : null}
                      onOpen={(index) => setOpenSource({ message: i, index })}
                    />
                    {m.text && !m.pending && (
                      <div className="-mt-2 -ml-1.5 flex">
                        <CopyButton text={m.text} />
                      </div>
                    )}
                  </div>
                ),
              )}
            </div>
          )}
        </div>

        {showJump && (
          <button
            type="button"
            onClick={jump}
            className="absolute bottom-28 left-1/2 flex -translate-x-1/2 items-center gap-1 rounded-full border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-xs font-semibold text-primary shadow-card hover:bg-surface-container"
          >
            <Icon name="arrow_downward" className="!text-base" /> Jump to latest
          </button>
        )}

        {loaded && messages.length > 0 && (
          <div className="px-4 pt-2 pb-4 sm:px-8 sm:pb-6">
            <div className="mx-auto w-full max-w-[640px]">
              {composer}
              <p className="mt-1.5 text-center text-xs text-on-surface-variant [@media(max-height:720px)]:hidden">
                Enter to send, Shift+Enter for a new line
              </p>
            </div>
          </div>
        )}
      </div>

      {shownSource && <SourcePanel source={shownSource} groupId={groupId} onClose={closeSource} />}
    </div>
  );
}
