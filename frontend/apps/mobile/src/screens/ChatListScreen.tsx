import { useNavigation } from "@react-navigation/native";
import type { NativeStackNavigationProp } from "@react-navigation/native-stack";
import { useState } from "react";
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, Text, View } from "react-native";
import {
  useDeleteChatMutation,
  useListChatsQuery,
  useListGroupsQuery,
  useMeQuery,
  type ChatOut,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList } from "../navigation";
import { Button, ChoiceField, EmptyState, Icon, card, font, pageTitle } from "../ui";

/** The Chat tab: pick a folder, then open one of its chats or start a new one. */
export function ChatListScreen() {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const { data: groups } = useListGroupsQuery();
  const { data: me } = useMeQuery();
  const [choice, setChoice] = useState("");
  const groupId = choice || groups?.[0]?.id || "";
  const {
    data: chats,
    isLoading,
    isFetching,
    refetch,
  } = useListChatsQuery({ groupId }, { skip: !groupId });
  const [remove, { isLoading: removing }] = useDeleteChatMutation();
  const [confirming, setConfirming] = useState<string | null>(null);

  if (me && !me.can_chat) {
    return (
      <View style={{ padding: 16 }}>
        <EmptyState
          icon="admin-panel-settings"
          title="Admins do not chat"
          text="Your account sets up folders, documents and access. Chat is for the people you give access to."
        />
      </View>
    );
  }

  if (groups?.length === 0) {
    return (
      <View style={{ padding: 16 }}>
        <EmptyState
          icon="folder-open"
          title="No documents to chat with"
          text="Create a folder and upload a file first."
        />
      </View>
    );
  }

  const open = (chat: ChatOut | null) =>
    navigation.navigate("ChatRoom", {
      chatId: chat?.id ?? null,
      groupId,
      title: chat?.title ?? "New chat",
    });

  return (
    <ScrollView
      contentContainerStyle={{ padding: 16, gap: 16 }}
      refreshControl={
        <RefreshControl refreshing={isFetching && !isLoading} onRefresh={() => void refetch()} />
      }
    >
      <Text style={pageTitle}>Chat</Text>
      <ChoiceField
        label="Folder"
        value={groupId}
        onChange={setChoice}
        options={(groups ?? []).map((g) => ({ value: g.id, label: g.name }))}
      />
      <Button
        title="New chat"
        icon="add"
        onPress={() => open(null)}
        disabled={!groupId}
        fullWidth
      />
      {isLoading && <ActivityIndicator color={colors.primary} />}
      {chats?.length === 0 && (
        <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
          No chats in this folder yet. Start one with "New chat".
        </Text>
      )}
      {chats?.map((c) => (
        <View key={c.id} style={card}>
          <View style={{ flexDirection: "row", alignItems: "center" }}>
            <Pressable
              accessibilityRole="button"
              onPress={() => open(c)}
              style={{ flex: 1, padding: 14, gap: 2 }}
            >
              <Text
                numberOfLines={1}
                style={{ fontFamily: font.headline, fontSize: 15, color: colors.primary }}
              >
                {c.title}
              </Text>
              <Text style={{ fontFamily: font.body, fontSize: 12, color: colors.onSurfaceVariant }}>
                {new Date(c.updated_at).toLocaleDateString("en")}
              </Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Delete chat ${c.title}`}
              onPress={() => setConfirming(confirming === c.id ? null : c.id)}
              style={{ padding: 14 }}
            >
              <Icon name="delete" size={22} color={colors.outline} />
            </Pressable>
          </View>
          {confirming === c.id && (
            <View
              style={{
                gap: 8,
                padding: 14,
                backgroundColor: colors.surfaceContainerLow,
                borderTopWidth: 1,
                borderTopColor: colors.outlineVariant,
              }}
            >
              <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
                Delete this chat and its messages?
              </Text>
              <Button
                title="Delete"
                variant="danger"
                loading={removing}
                onPress={async () => {
                  await remove({ chatId: c.id });
                  setConfirming(null);
                }}
                fullWidth
              />
              <Button
                title="Keep"
                variant="secondary"
                onPress={() => setConfirming(null)}
                fullWidth
              />
            </View>
          )}
        </View>
      ))}
    </ScrollView>
  );
}
