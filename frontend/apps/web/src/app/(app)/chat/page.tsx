"use client";

import Link from "next/link";
import { useState } from "react";
import {
  builtInModel,
  useListAgentsQuery,
  useListChatsQuery,
  type ChatOut,
} from "@inhouse/api-client";
import { useOrgGroups } from "@/lib/tenant";
import { ChatPanel } from "@/components/chat/ChatPanel";
import { ChatSidebar } from "@/components/chat/ChatSidebar";
import { EmptyState, Icon } from "@/components/ui";

export default function ChatPage() {
  const { data: groups } = useOrgGroups();
  const { data: agents = [] } = useListAgentsQuery();
  const [groupChoice, setGroupChoice] = useState("");
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  // Changes when the user opens a chat or starts a new one, so the panel starts fresh.
  const [panelKey, setPanelKey] = useState(0);
  const [agentChoice, setAgentChoice] = useState<string | null>(null);

  const groupId = groupChoice || groups?.[0]?.id || "";
  const { data: chats = [] } = useListChatsQuery({ groupId }, { skip: !groupId });
  const agentId = agentChoice ?? builtInModel(agents)?.id ?? null; // built-in is the default

  function openChat(chat: ChatOut | null) {
    setActiveChatId(chat?.id ?? null);
    setPanelKey((k) => k + 1);
    // Each chat remembers its model; a new chat starts on the built-in one.
    setAgentChoice(
      chat?.agent_id && agents.some((a) => a.id === chat.agent_id && !a.egress_blocked)
        ? chat.agent_id
        : null,
    );
  }

  const [sidebarOpen, setSidebarOpen] = useState(false);

  return (
    <div className="h-app-fill flex flex-col gap-3 py-3 [@media(max-height:720px)]:gap-2 [@media(max-height:720px)]:py-2">
      <div className="flex items-center gap-3 md:[@media(max-height:720px)]:sr-only">
        <button
          type="button"
          aria-label="Toggle chat list"
          aria-expanded={sidebarOpen}
          aria-controls="chat-sidebar"
          onClick={() => setSidebarOpen((o) => !o)}
          className="border border-outline-variant bg-surface-container-lowest p-2 text-primary md:hidden"
        >
          <Icon name={sidebarOpen ? "close" : "menu"} />
        </button>
        <h1 className="font-headline text-2xl font-extrabold tracking-tight text-primary">Chat</h1>
        <p className="hidden truncate text-sm text-on-surface-variant sm:block">
          Answers come from the selected group, with sources.
        </p>
      </div>
      {groups?.length === 0 ? (
        <EmptyState
          icon="folder_open"
          title="No documents to chat with"
          text="Create a note group and upload a file first."
          action={
            <Link href="/library" className="font-bold text-primary underline">
              Go to the library
            </Link>
          }
        />
      ) : (
        groupId && (
          <div className="flex min-h-0 flex-1 flex-col gap-3 md:grid md:grid-cols-[280px_1fr] md:gap-4">
            <div
              id="chat-sidebar"
              className={`${sidebarOpen ? "block" : "hidden"} max-h-[50%] overflow-y-auto md:block md:max-h-none`}
            >
              <ChatSidebar
                groups={groups ?? []}
                groupId={groupId}
                onGroupChange={(id) => {
                  setGroupChoice(id);
                  openChat(null);
                }}
                chats={chats}
                activeId={activeChatId}
                onSelect={(c) => {
                  openChat(c);
                  setSidebarOpen(false);
                }}
                onNew={() => {
                  openChat(null);
                  setSidebarOpen(false);
                }}
                onDeleted={(id) => id === activeChatId && openChat(null)}
              />
            </div>
            <ChatPanel
              key={`${groupId}-${panelKey}`}
              groupId={groupId}
              initialChatId={activeChatId}
              agents={agents}
              agentId={agentId}
              onAgentChange={setAgentChoice}
              onChatCreated={setActiveChatId}
            />
          </div>
        )
      )}
    </div>
  );
}
