"use client";

import { useState } from "react";
import { useDeleteChatMutation, type ChatOut } from "@inhouse/api-client";
import { Button, Icon, SelectField } from "../ui";

/** The chats of one note group. Each chat is independent; delete removes it and its messages. */
export function ChatSidebar({
  groups,
  groupId,
  onGroupChange,
  chats,
  activeId,
  onSelect,
  onNew,
  onDeleted,
}: {
  groups: { id: string; name: string }[];
  groupId: string;
  onGroupChange: (id: string) => void;
  chats: ChatOut[];
  activeId: string | null;
  onSelect: (chat: ChatOut) => void;
  onNew: () => void;
  onDeleted: (id: string) => void;
}) {
  const [remove, { isLoading }] = useDeleteChatMutation();
  const [confirming, setConfirming] = useState<string | null>(null);

  return (
    <div className="space-y-3">
      <SelectField
        id="group"
        label="Note group"
        value={groupId}
        onChange={(e) => onGroupChange(e.target.value)}
        options={groups.map((g) => ({ value: g.id, label: g.name }))}
      />
      <Button icon="add" onClick={onNew} className="w-full">
        New chat
      </Button>
      {chats.length > 0 && (
        <p className="pt-2 text-[11px] font-semibold tracking-[0.2em] text-on-surface-variant uppercase">
          Chats · {chats.length}
        </p>
      )}
      {chats.length === 0 && (
        <p className="border border-dashed border-outline-variant p-4 text-sm text-on-surface-variant">
          No chats yet. Ask a question to start one.
        </p>
      )}
      {chats.map((c) => (
        <div
          key={c.id}
          className={`border transition-all ${
            c.id === activeId
              ? "border-primary bg-surface-container-lowest shadow-card"
              : "border-outline-variant bg-surface-container-lowest hover:border-outline"
          }`}
        >
          <div className="flex items-center">
            <button
              onClick={() => onSelect(c)}
              aria-current={c.id === activeId ? "true" : undefined}
              className="flex min-w-0 flex-1 items-center gap-3 px-3 py-3 text-left"
            >
              <Icon
                name="chat_bubble"
                className={`!text-lg ${c.id === activeId ? "text-primary" : "text-outline"}`}
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-bold text-primary">{c.title}</span>
                <span className="text-xs text-on-surface-variant">
                  {new Date(c.updated_at).toLocaleDateString("en")}
                </span>
              </span>
            </button>
            <button
              aria-label={`Delete chat ${c.title}`}
              onClick={() => setConfirming(confirming === c.id ? null : c.id)}
              className="px-3 py-3 text-outline hover:text-error"
            >
              <Icon name="delete" />
            </button>
          </div>
          {confirming === c.id && (
            <div className="flex items-center gap-2 border-t border-outline-variant bg-surface-container-low p-2">
              <span className="flex-1 text-xs">Delete this chat?</span>
              <Button
                variant="danger"
                loading={isLoading}
                className="!px-3 !py-1.5"
                onClick={async () => {
                  await remove({ chatId: c.id });
                  setConfirming(null);
                  onDeleted(c.id);
                }}
              >
                Delete
              </Button>
              <Button
                variant="secondary"
                className="!px-3 !py-1.5"
                onClick={() => setConfirming(null)}
              >
                Keep
              </Button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
