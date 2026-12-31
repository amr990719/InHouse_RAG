"use client";

import Link from "next/link";
import { useState } from "react";
import {
  defaultModel,
  useListAgentsQuery,
  useListChatsQuery,
  useListWorkspaceChatsQuery,
  useMeQuery,
  useWorkspace,
  type ChatOut,
} from "@inhouse/api-client";
import { useOrgGroups } from "@/lib/tenant";
import { ALL_FOLDERS, ChatPanel } from "@/components/chat/ChatPanel";
import { ChatSidebar } from "@/components/chat/ChatSidebar";
import { EmptyState, Icon } from "@/components/ui";

export default function ChatPage() {
  const { data: groups } = useOrgGroups();
  const { data: agents = [] } = useListAgentsQuery();
  const { data: me } = useMeQuery();
  const { org } = useWorkspace();
  // /chat?folder=<id> (from the library) starts in that folder
  const [groupChoice, setGroupChoice] = useState(() =>
    typeof window === "undefined"
      ? ""
      : (new URLSearchParams(window.location.search).get("folder") ?? ""),
  );
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  // Changes when the user opens a chat or starts a new one, so the panel starts fresh.
  const [panelKey, setPanelKey] = useState(0);
  const [agentChoice, setAgentChoice] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const known = groupChoice === ALL_FOLDERS || groups?.some((g) => g.id === groupChoice);
  // Members of a company start with everything they may read; alone, with the first folder.
  const first = me?.role === "member" && (groups?.length ?? 0) > 1 ? ALL_FOLDERS : groups?.[0]?.id;
  const groupId = (known ? groupChoice : me && first) || "";
  const all = groupId === ALL_FOLDERS;
  const inFolder = useListChatsQuery({ groupId }, { skip: !groupId || all });
  const everywhere = useListWorkspaceChatsQuery({ orgId: org?.id ?? "" }, { skip: !all || !org });
  const chats = (all ? everywhere.data : inFolder.data) ?? [];
  const agentId = agentChoice ?? defaultModel(agents)?.id ?? null; // hosted model, else built-in

  function openChat(chat: ChatOut | null) {
    setActiveChatId(chat?.id ?? null);
    setPanelKey((k) => k + 1);
    // Each chat remembers its model; a new chat starts on the default one.
    setAgentChoice(
      chat?.agent_id && agents.some((a) => a.id === chat.agent_id && !a.egress_blocked)
        ? chat.agent_id
        : null,
    );
  }

  return (
    <div className="h-app-fill app-bleed flex flex-col bg-surface-container-lowest">
      <h1 className="sr-only">Chat</h1>
      {me && !me.can_chat ? (
        <div className="p-6">
          <EmptyState
            icon="shield_person"
            title="Admins do not chat"
            text="Your account sets up folders, documents and access. Chat is for the people you give access to."
            action={
              <Link href="/settings/access" className="font-bold text-primary underline">
                Go to access
              </Link>
            }
          />
        </div>
      ) : groups?.length === 0 ? (
        <div className="p-6">
          <EmptyState
            icon="folder_open"
            title="No documents to chat with"
            text="No folder is open to you yet. Ask your admin for access, or add your own documents in the library."
            action={
              <Link href="/library" className="font-bold text-primary underline">
                Go to the library
              </Link>
            }
          />
        </div>
      ) : (
        groupId && (
          <div className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-[260px_minmax(0,1fr)]">
            <div className="flex items-center border-b border-outline-variant px-3 py-2 md:hidden">
              <button
                type="button"
                aria-label="Toggle chat list"
                aria-expanded={sidebarOpen}
                aria-controls="chat-sidebar"
                onClick={() => setSidebarOpen((o) => !o)}
                className="flex size-10 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container"
              >
                <Icon name={sidebarOpen ? "close" : "menu"} className="!text-xl" />
              </button>
            </div>
            <div
              id="chat-sidebar"
              className={`${sidebarOpen ? "block" : "hidden"} max-h-[50%] overflow-y-auto bg-surface-container-low md:block md:max-h-none`}
            >
              <ChatSidebar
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
              groups={groups ?? []}
              groupId={groupId}
              onGroupChange={(id) => {
                setGroupChoice(id);
                openChat(null);
              }}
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
