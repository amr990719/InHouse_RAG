"use client";

import { useState } from "react";
import { useDeleteChatMutation, type ChatOut } from "@inhouse/api-client";
import { Icon } from "../ui";

const DAY = 24 * 60 * 60 * 1000;

/** Splits chats into Today, Last 7 days and Older, newest first, dropping empty sections. */
function bySection(chats: ChatOut[], now = new Date()) {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const sections: { label: string; chats: ChatOut[] }[] = [
    { label: "Today", chats: [] },
    { label: "Last 7 days", chats: [] },
    { label: "Older", chats: [] },
  ];
  const sorted = [...chats].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  for (const c of sorted) {
    const t = new Date(c.updated_at).getTime();
    const i = t >= startOfToday ? 0 : t >= startOfToday - 6 * DAY ? 1 : 2;
    sections[i].chats.push(c);
  }
  return sections.filter((s) => s.chats.length > 0);
}

/** The chats of one folder, or those over all folders. Each chat is independent; delete removes it and its messages. */
export function ChatSidebar({
  chats,
  activeId,
  onSelect,
  onNew,
  onDeleted,
}: {
  chats: ChatOut[];
  activeId: string | null;
  onSelect: (chat: ChatOut) => void;
  onNew: () => void;
  onDeleted: (id: string) => void;
}) {
  const [remove, { isLoading }] = useDeleteChatMutation();
  const [confirming, setConfirming] = useState<string | null>(null);

  return (
    <nav aria-label="Chats" className="flex flex-col gap-5 px-3 py-4">
      <button
        type="button"
        onClick={onNew}
        aria-current={activeId === null ? "page" : undefined}
        className={`flex h-10 items-center gap-2.5 rounded-lg px-2.5 text-left text-[15px] transition-colors ${
          activeId === null
            ? "bg-surface-container-high font-medium text-primary"
            : "text-on-surface hover:bg-surface-container"
        }`}
      >
        <Icon
          name="edit_square"
          className={`!text-lg ${activeId === null ? "text-primary" : "text-on-surface-variant"}`}
        />
        New chat
      </button>

      {chats.length === 0 && (
        <p className="px-2.5 text-sm text-on-surface-variant">
          No chats yet. Ask a question to start one.
        </p>
      )}

      {bySection(chats).map((section) => (
        <div key={section.label} className="flex flex-col">
          <p className="px-2.5 pb-1 text-[13px] text-on-surface-variant">{section.label}</p>
          {section.chats.map((c) => {
            const active = c.id === activeId;
            return (
              <div key={c.id}>
                <div
                  className={`group flex h-10 items-center rounded-lg pr-1 transition-colors ${
                    active ? "bg-surface-container-high" : "hover:bg-surface-container"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelect(c)}
                    aria-current={active ? "page" : undefined}
                    className={`h-full min-w-0 flex-1 truncate rounded-lg px-2.5 text-left text-[15px] ${
                      active ? "font-medium text-on-surface" : "text-on-surface"
                    }`}
                  >
                    {c.title}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete chat ${c.title}`}
                    aria-expanded={confirming === c.id}
                    onClick={() => setConfirming(confirming === c.id ? null : c.id)}
                    className={`flex size-8 shrink-0 items-center justify-center rounded-md text-on-surface-variant hover:bg-surface-container-highest hover:text-error focus-visible:opacity-100 ${
                      active || confirming === c.id ? "" : "md:opacity-0 md:group-hover:opacity-100"
                    }`}
                  >
                    <Icon name="delete" className="!text-lg" />
                  </button>
                </div>
                {confirming === c.id && (
                  <div className="mx-1 mt-1 mb-2 flex items-center gap-2 rounded-lg border border-outline-variant bg-surface-container-lowest p-2">
                    <span className="flex-1 text-sm">Delete this chat?</span>
                    <button
                      type="button"
                      disabled={isLoading}
                      onClick={async () => {
                        await remove({ chatId: c.id });
                        setConfirming(null);
                        onDeleted(c.id);
                      }}
                      className="rounded-md bg-error px-3 py-1.5 text-sm font-semibold text-on-error hover:opacity-90 disabled:opacity-50"
                    >
                      Delete
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirming(null)}
                      className="rounded-md px-3 py-1.5 text-sm font-medium text-on-surface-variant hover:bg-surface-container"
                    >
                      Keep
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
