"use client";

import Link from "next/link";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  api,
  applyEvent,
  errorMessage,
  isGenerating,
  modelLabel,
  streamMessage,
  toView,
  usePollChat,
  useCreateChatMutation,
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
import { Button, DotPattern, Icon, IconTile, Notice } from "../ui";
import { ModelPicker } from "./ModelPicker";

function Sources({ sources }: { sources: ChatSource[] }) {
  if (sources.length === 0) return null;
  return (
    <div className="mt-3 border-t border-outline-variant pt-3">
      <p className="mb-2 text-[10px] font-semibold tracking-[0.2em] text-on-surface-variant uppercase">
        Sources
      </p>
      <div className="flex flex-wrap gap-2">
        {sources.map((s) => (
          <details
            key={s.index}
            className="group max-w-full border border-outline-variant bg-surface text-xs open:basis-full open:border-primary"
          >
            <summary className="flex cursor-pointer list-none items-center gap-1.5 truncate px-2 py-1.5 text-primary hover:bg-primary-fixed [&::-webkit-details-marker]:hidden">
              <span className="flex size-5 items-center justify-center bg-primary text-[10px] font-bold text-on-primary">
                {s.index}
              </span>
              <Icon name="description" className="!text-sm text-outline" />
              <span className="truncate font-semibold">{s.filename}</span>
              {s.page ? <span className="text-on-surface-variant">p. {s.page}</span> : null}
            </summary>
            <p className="border-t border-outline-variant p-2 text-on-surface-variant">
              {s.snippet}…
            </p>
          </details>
        ))}
      </div>
    </div>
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
      className="text-outline hover:text-primary"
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
      className="mt-2 flex items-center gap-2 text-sm text-on-surface-variant"
    >
      <Icon name="progress_activity" className="animate-spin" />
      <span>Thinking…</span>
    </div>
  );
}

export function ChatPanel({
  groupId,
  initialChatId,
  agents,
  agentId,
  onAgentChange,
  onChatCreated,
}: {
  groupId: string;
  /** null = a new chat that is created when the first message is sent. */
  initialChatId: string | null;
  agents: AgentOut[];
  agentId: string | null;
  onAgentChange: (id: string) => void;
  onChatCreated: (id: string) => void;
}) {
  const dispatch = useAppDispatch();
  const [createChat] = useCreateChatMutation();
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
  const { data: emb } = useGetGroupEmbeddingsQuery({ groupId }, { pollingInterval: poll });
  const blocked = emb?.can_chat === false;
  const buildingModel = emb?.models.find((m) => m.status === "building");
  const wantedPoll = buildingModel ? 3000 : 0;
  if (wantedPoll !== poll) setPoll(wantedPoll);
  const savedAgent = agents.find((a) => a.id === detail?.agent_id);
  const nearBottom = useRef(true);
  const [showJump, setShowJump] = useState(false);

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
    t.style.height = `${Math.min(t.scrollHeight, 144)}px`;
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
        const r = await createChat({ groupId, chatCreate: { agent_id: agentId } });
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

  return (
    <div className="flex min-h-0 flex-1 flex-col border border-outline-variant bg-surface-container-lowest">
      <div className="relative flex min-h-0 flex-1 flex-col">
        <div
          ref={scroller}
          onScroll={onScroll}
          role="log"
          aria-live="polite"
          aria-label="Conversation"
          className="min-h-0 flex-1 overflow-y-auto p-4"
        >
          <div className="mx-auto flex min-h-full max-w-3xl flex-col gap-5">
            {blocked && (
              <div className="flex flex-wrap items-center gap-3 border border-warning bg-warning-container p-4 text-sm text-on-warning-container">
                <Icon name="warning" />
                <span className="min-w-0 flex-1">
                  {"This group has no search model that is ready yet. "}
                  {org?.role === "admin"
                    ? "Check the group's search models in the library."
                    : "Ask your admin to check the group's search models."}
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
                {buildingModel.model} is still indexing ({buildingModel.indexed} of{" "}
                {buildingModel.total}). Answers use the models that are ready.
              </p>
            )}
            {!loaded && <p className="text-on-surface-variant">Loading…</p>}
            {loaded && messages.length === 0 && (
              <div className="relative my-auto flex flex-col items-center overflow-hidden px-4 py-12 text-center text-on-surface-variant [@media(max-height:720px)]:py-2">
                <DotPattern className="text-outline-variant opacity-50 [mask-image:radial-gradient(circle,black,transparent_70%)]" />
                <IconTile
                  icon="forum"
                  size="lg"
                  className="relative mb-5 [@media(max-height:720px)]:hidden"
                />
                <h2 className="relative mb-2 font-headline text-2xl font-extrabold tracking-tight text-primary">
                  Ask your documents
                </h2>
                <p className="relative mb-6 max-w-md">
                  Ask a question about the documents in this group. Every answer cites the file and
                  page it came from.
                </p>
                <div className="relative flex flex-wrap justify-center gap-2">
                  {EXAMPLES.map((ex) => (
                    <button
                      key={ex}
                      type="button"
                      onClick={() => {
                        setInput(ex);
                        textarea.current?.focus();
                      }}
                      className="inline-flex items-center gap-2 border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm text-primary transition-all hover:border-primary hover:bg-primary-fixed"
                    >
                      <Icon name="auto_awesome" className="!text-base text-secondary" />
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className={m.role === "user" ? "flex flex-col items-end" : "flex gap-3"}>
                {m.role === "assistant" && (
                  <IconTile icon="smart_toy" size="sm" tone="solid" className="mt-5" />
                )}
                <div
                  className={
                    m.role === "user" ? "flex max-w-[90%] flex-col items-end" : "min-w-0 flex-1"
                  }
                >
                  <div className="mb-1 flex items-center gap-2 text-[10px] font-semibold tracking-[0.2em] text-on-surface-variant uppercase">
                    {m.role === "user" ? "You" : "Assistant"}
                    {m.role === "assistant" && m.text && !m.pending && <CopyButton text={m.text} />}
                  </div>
                  <div
                    className={`px-4 py-3 leading-relaxed ${
                      m.role === "user"
                        ? "bg-primary text-on-primary shadow-sm"
                        : "max-w-full border border-outline-variant bg-surface"
                    }`}
                  >
                    {m.text && <p className="whitespace-pre-wrap">{m.text}</p>}
                    {m.role === "assistant" && m.pending && <Thinking />}
                    {m.role === "assistant" && <Sources sources={m.sources} />}
                    {m.notice && <p className="mt-2 text-sm text-on-surface-variant">{m.notice}</p>}
                    {m.error && (
                      <div className="mt-2">
                        <Notice tone="error">{m.error}</Notice>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
        {showJump && (
          <button
            type="button"
            onClick={jump}
            className="absolute bottom-3 left-1/2 flex -translate-x-1/2 items-center gap-1 border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-xs font-bold text-primary shadow-card hover:bg-primary-fixed"
          >
            <Icon name="arrow_downward" className="!text-base" /> Jump to latest
          </button>
        )}
      </div>
      <form
        method="post"
        onSubmit={send}
        className="border-t border-outline-variant bg-surface-container-low p-2 sm:p-3"
      >
        <div className="mx-auto max-w-3xl space-y-1 border border-outline-variant bg-surface-container-lowest p-1.5 shadow-sm transition-shadow focus-within:border-primary focus-within:shadow-[0_0_0_3px_var(--color-primary-fixed)]">
          <textarea
            ref={textarea}
            aria-label="Message"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            rows={1}
            disabled={blocked}
            autoComplete="off"
            autoCorrect="off"
            autoCapitalize="off"
            spellCheck={false}
            placeholder="Ask about your documents…"
            className="w-full resize-none bg-transparent px-2 py-1.5 text-sm outline-none focus-visible:outline-none"
          />
          {savedAgent?.egress_blocked && agentId !== savedAgent.id && (
            <p className="text-xs text-on-surface-variant">
              This chat used {modelLabel(savedAgent)}, which your company policy blocks. Using the
              built-in model instead.
            </p>
          )}
          <div className="flex items-center justify-between gap-2">
            <ModelPicker
              agents={agents}
              value={agentId}
              onChange={onAgentChange}
              disabled={working}
            />
            {working ? (
              <Button
                type="button"
                variant="secondary"
                icon="stop"
                compact
                onClick={() => void stop()}
              >
                Stop
              </Button>
            ) : (
              <Button type="submit" icon="send" compact disabled={!input.trim() || blocked}>
                Send
              </Button>
            )}
          </div>
        </div>
        <p className="mx-auto mt-1.5 max-w-3xl text-[11px] text-on-surface-variant [@media(max-height:720px)]:hidden">
          Enter to send, Shift+Enter for a new line
        </p>
      </form>
    </div>
  );
}
