import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { fetch as expoFetch } from "expo/fetch";
import { useEffect, useRef, useState, type ComponentRef } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import {
  api,
  applyEvent,
  defaultModel,
  errorMessage,
  isGenerating,
  streamMessage,
  toView,
  useCreateChatMutation,
  useGetChatQuery,
  useGetGroupEmbeddingsQuery,
  useListAgentsQuery,
  useListGroupsQuery,
  usePollChat,
  useStopAnswerMutation,
  useWorkspace,
  type ChatMessageView,
} from "@inhouse/api-client";
import { useAppDispatch } from "@inhouse/store";
import { colors } from "@inhouse/ui-tokens";
import { ModelPicker } from "../components/ModelPicker";
import type { RootStackParamList } from "../navigation";
import { Button, Notice, font } from "../ui";

export function ChatRoomScreen({
  route,
  navigation,
}: NativeStackScreenProps<RootStackParamList, "ChatRoom">) {
  const { groupId, chatId: initialChatId } = route.params;
  const dispatch = useAppDispatch();
  const { data: agents = [] } = useListAgentsQuery();
  const [createChat] = useCreateChatMutation();
  const [stopAnswer] = useStopAnswerMutation();
  const chatId = useRef<string | null>(initialChatId);
  const { data: detail } = useGetChatQuery(
    { chatId: initialChatId ?? "" },
    { skip: !initialChatId, refetchOnMountOrArgChange: true },
  );
  const [messages, setMessages] = useState<ChatMessageView[]>([]);
  const [loaded, setLoaded] = useState(!initialChatId);
  const [agentChoice, setAgentChoice] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  // The server keeps writing an answer after the screen is closed or the connection drops.
  const [polling, setPolling] = useState(false);
  const working = busy || polling;
  const abort = useRef<AbortController | null>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const agentId = agentChoice ?? defaultModel(agents)?.id ?? null; // hosted model, else built-in

  useEffect(() => {
    if (detail && !loaded) {
      setMessages(detail.messages.map(toView));
      setLoaded(true);
      if (isGenerating(detail)) setPolling(true); // came back while it is still being written
      // The chat remembers its model (if it still exists).
      if (detail.agent_id && agents.some((a) => a.id === detail.agent_id && !a.egress_blocked))
        setAgentChoice(detail.agent_id);
    }
  }, [detail, loaded, agents]);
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
  useEffect(() => () => abort.current?.abort(), []);

  function patchLast(fn: (m: ChatMessageView) => ChatMessageView) {
    setMessages((all) => [...all.slice(0, -1), fn(all[all.length - 1])]);
  }

  const [embPoll, setEmbPoll] = useState(0);
  const { data: emb } = useGetGroupEmbeddingsQuery({ groupId }, { pollingInterval: embPoll });
  const { org } = useWorkspace();
  const { data: groups } = useListGroupsQuery();
  const blocked = emb?.can_chat === false;
  const building = emb?.models.find((m) => m.status === "building");
  if (!!building !== embPoll > 0) setEmbPoll(building ? 3000 : 0);

  async function send() {
    const question = input.trim();
    if (!question || working) return;
    setInput("");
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
          patchLast((m) => ({ ...m, error: errorMessage(r.error) }));
          return;
        }
        chatId.current = r.data.id;
      }
      await streamMessage(
        chatId.current,
        { message: question, agent_id: agentId },
        (ev) => {
          received = true;
          if (ev.type === "title") navigation.setOptions({ title: ev.title });
          patchLast((m) => applyEvent(m, ev));
        },
        // React Native's built-in fetch cannot stream; expo/fetch can.
        { signal: abort.current.signal, fetch: expoFetch as unknown as typeof fetch },
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      if (received) follow = true;
      else patchLast((m) => ({ ...m, error: "The connection was lost. Please try again." }));
    } finally {
      if (follow) setPolling(true);
      else patchLast((m) => ({ ...m, pending: false }));
      setBusy(false);
      dispatch(api.util.invalidateTags(["Chats"]));
    }
  }

  async function stop() {
    abort.current?.abort();
    if (chatId.current) await stopAnswer({ chatId: chatId.current });
  }

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
      keyboardVerticalOffset={90}
    >
      <ScrollView
        ref={scroll}
        contentContainerStyle={{ padding: 16, gap: 16, flexGrow: 1 }}
        keyboardShouldPersistTaps="handled"
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}
      >
        {blocked && (
          <View style={{ padding: 12, gap: 8, backgroundColor: colors.warningContainer }}>
            <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onWarningContainer }}>
              This group has no search model that is ready yet. Ask your admin to check the group's
              search models.
            </Text>
            {org?.role === "admin" && (
              <Button
                title="Open library"
                icon="folder"
                onPress={() =>
                  navigation.navigate("Group", {
                    groupId,
                    name: groups?.find((g) => g.id === groupId)?.name ?? "Group",
                  })
                }
              />
            )}
          </View>
        )}
        {!blocked && building && (
          <Text style={{ fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant }}>
            {`${building.model} is still indexing (${building.indexed} of ${building.total}). Answers use the models that are ready.`}
          </Text>
        )}
        {!loaded && <ActivityIndicator color={colors.primary} />}
        {loaded && messages.length === 0 && (
          <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
            Ask a question about the documents in this group.
          </Text>
        )}
        {messages.map((m, i) => (
          <View key={i} style={{ alignItems: m.role === "user" ? "flex-end" : "flex-start" }}>
            <View
              style={{
                maxWidth: "90%",
                padding: 12,
                gap: 8,
                backgroundColor: m.role === "user" ? colors.primary : colors.surfaceContainerLowest,
                borderWidth: m.role === "user" ? 0 : 1,
                borderColor: colors.outlineVariant,
              }}
            >
              {!!m.text && (
                <Text
                  style={{
                    fontFamily: font.body,
                    fontSize: 15,
                    color: m.role === "user" ? colors.onPrimary : colors.onSurface,
                  }}
                >
                  {m.text}
                </Text>
              )}
              {m.role === "assistant" && m.pending && (
                <View
                  accessibilityRole="progressbar"
                  style={{ flexDirection: "row", alignItems: "center", gap: 8 }}
                >
                  <ActivityIndicator size="small" color={colors.onSurfaceVariant} />
                  <Text
                    style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}
                  >
                    Thinking…
                  </Text>
                </View>
              )}
              {m.role === "assistant" && m.sources.length > 0 && (
                <View
                  style={{
                    gap: 2,
                    borderTopWidth: 1,
                    borderTopColor: colors.outlineVariant,
                    paddingTop: 8,
                  }}
                >
                  <Text
                    style={{
                      fontFamily: font.semibold,
                      fontSize: 11,
                      letterSpacing: 1.6,
                      color: colors.onSurfaceVariant,
                      textTransform: "uppercase",
                    }}
                  >
                    Sources
                  </Text>
                  {m.sources.map((s) => (
                    <Text
                      key={s.index}
                      style={{ fontFamily: font.body, fontSize: 13, color: colors.primary }}
                    >
                      [{s.index}] {s.filename}
                      {s.page ? ` · page ${s.page}` : ""}
                    </Text>
                  ))}
                </View>
              )}
              {m.notice && (
                <Text
                  style={{ fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant }}
                >
                  {m.notice}
                </Text>
              )}
              {m.error && <Notice tone="error">{m.error}</Notice>}
            </View>
          </View>
        ))}
      </ScrollView>
      <View
        style={{
          gap: 8,
          padding: 12,
          borderTopWidth: 1,
          borderTopColor: colors.outlineVariant,
          backgroundColor: colors.surface,
        }}
      >
        <TextInput
          editable={!blocked}
          value={input}
          onChangeText={setInput}
          placeholder="Ask about your documents…"
          placeholderTextColor={colors.outline}
          multiline
          autoComplete="off"
          autoCorrect={false}
          spellCheck={false}
          autoCapitalize="none"
          importantForAutofill="no"
          textContentType="none"
          style={{
            maxHeight: 100,
            borderWidth: 1,
            borderColor: colors.outlineVariant,
            backgroundColor: colors.surfaceContainerLowest,
            paddingHorizontal: 12,
            paddingVertical: 10,
            fontFamily: font.body,
            fontSize: 15,
          }}
        />
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
          }}
        >
          <ModelPicker
            agents={agents}
            value={agentId}
            onChange={setAgentChoice}
            disabled={working}
          />
          {working ? (
            <Button title="Stop" icon="stop" variant="secondary" onPress={() => void stop()} />
          ) : (
            <Button
              title="Send"
              icon="send"
              onPress={() => void send()}
              disabled={!input.trim() || blocked}
            />
          )}
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}
