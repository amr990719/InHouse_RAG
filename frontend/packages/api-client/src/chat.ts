import { useEffect, useRef } from "react";
import { getApiClientConfig } from "./emptyApi";
import type { ChatDetail, MessageIn, MessageOut } from "./generated";

export interface ChatSource {
  index: number;
  document_id: string;
  filename: string;
  page: number | null;
  /** Last page, when the excerpt runs over a page break. */
  page_to?: number | null;
  heading?: string;
  /** Folder name, only in a chat over several folders. */
  folder?: string;
  snippet: string;
}

export type ChatEvent =
  | { type: "title"; title: string }
  | { type: "sources"; sources: ChatSource[] }
  | { type: "token"; text: string }
  | { type: "notice"; text: string }
  | { type: "error"; detail: string; code?: string }
  | { type: "done" };

/** Where an excerpt stands, e.g. "HR · Leave > Annual leave · Pages 3 to 4". */
export function sourcePlace(s: ChatSource): string {
  const pages = !s.page
    ? ""
    : s.page_to && s.page_to !== s.page
      ? `Pages ${s.page} to ${s.page_to}`
      : `Page ${s.page}`;
  // "Report 2024 > Q3 > Expenses": the last two levels say where it is, the file name is above.
  const section = (s.heading ?? "").split(" > ").slice(-2).join(" > ");
  return [s.folder, section, pages].filter(Boolean).join(" · ");
}

/** A message as the screens show it. `pending` is true while the model is still working. */
export interface ChatMessageView {
  role: "user" | "assistant";
  text: string;
  sources: ChatSource[];
  notice?: string;
  error?: string;
  pending?: boolean;
}

export function toView(m: MessageOut): ChatMessageView {
  return {
    role: m.role,
    text: m.content,
    sources: m.sources as unknown as ChatSource[],
    error: m.error ?? undefined,
    pending: m.status === "generating", // still being written on the server
  };
}

/** True while the newest message is an answer the server is still writing. */
export function isGenerating(chat: ChatDetail): boolean {
  return chat.messages.at(-1)?.status === "generating";
}

/**
 * Checks back on a chat every `intervalMs` while `active`. The server keeps writing an answer after
 * the screen is closed, so a returning user (or a lost connection) follows it by polling.
 * `onGiveUp` runs after `maxFailures` failed checks in a row.
 */
export function usePollChat(
  chatId: string | null,
  active: boolean,
  fetchChat: (chatId: string) => Promise<ChatDetail>,
  onChat: (chat: ChatDetail) => void,
  onGiveUp: () => void,
  { intervalMs = 1500, maxFailures = 5 } = {},
): void {
  const latest = useRef({ fetchChat, onChat, onGiveUp });
  latest.current = { fetchChat, onChat, onGiveUp };
  useEffect(() => {
    if (!active || !chatId) return;
    let failures = 0;
    let stopped = false;
    const timer = setInterval(() => {
      latest.current
        .fetchChat(chatId)
        .then((chat) => {
          failures = 0;
          if (!stopped) latest.current.onChat(chat);
        })
        .catch(() => {
          if (++failures >= maxFailures && !stopped) latest.current.onGiveUp();
        });
    }, intervalMs);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [chatId, active, intervalMs, maxFailures]);
}

/** Folds one stream event into the assistant message being written. */
export function applyEvent(m: ChatMessageView, ev: ChatEvent): ChatMessageView {
  switch (ev.type) {
    case "token":
      return { ...m, text: m.text + ev.text };
    case "sources":
      return { ...m, sources: ev.sources };
    case "notice":
      return { ...m, notice: ev.text };
    case "error":
      return { ...m, error: ev.detail };
    case "done":
      return { ...m, pending: false };
    default:
      return m;
  }
}

/**
 * POST /api/v1/chats/{id}/messages and read the server-sent events. RTK Query cannot stream, so this
 * uses fetch. React Native needs a streaming fetch: pass `fetch` from "expo/fetch".
 */
export async function streamMessage(
  chatId: string,
  request: MessageIn,
  onEvent: (event: ChatEvent) => void,
  options: { signal?: AbortSignal; fetch?: typeof fetch } = {},
): Promise<void> {
  const config = getApiClientConfig();
  const doFetch = options.fetch ?? fetch;

  const send = async () => {
    const headers: Record<string, string> = { "content-type": "application/json" };
    const token = await config.getAccessToken?.();
    if (token) headers.authorization = `Bearer ${token}`;
    return doFetch(`${config.baseUrl}/api/v1/chats/${chatId}/messages`, {
      method: "POST",
      headers,
      body: JSON.stringify(request),
      signal: options.signal,
    });
  };

  let res = await send();
  if (res.status === 401 && (await config.refreshSession?.())) res = await send();
  if (!res.ok || !res.body) {
    const body = (await res.json().catch(() => ({}))) as { detail?: unknown; code?: string };
    // Plan errors (402/403) carry an object: {code, message, ...}.
    const d =
      typeof body.detail === "object" && body.detail
        ? (body.detail as Record<string, unknown>)
        : null;
    const text =
      typeof body.detail === "string"
        ? body.detail
        : typeof d?.message === "string"
          ? d.message
          : null;
    onEvent({
      type: "error",
      detail: text ?? "Could not send the message.",
      code: typeof d?.code === "string" ? d.code : body.code,
    });
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end: number;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const event = parseEvent(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
      if (event) onEvent(event);
    }
  }
}

function parseEvent(block: string): ChatEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
  }
  if (!name) return null;
  return { ...(data ? JSON.parse(data) : {}), type: name } as ChatEvent;
}
