import { useNavigation } from "@react-navigation/native";
import type { NativeStackNavigationProp } from "@react-navigation/native-stack";
import { useState } from "react";
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, Text, View } from "react-native";
import {
  errorMessage,
  useCreateGroupMutation,
  useGetEmbeddingQuery,
  useListGroupsQuery,
  useWorkspace,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList } from "../navigation";
import { Button, EmptyState, Icon, Notice, TextField, card, font, pageTitle } from "../ui";

export function LibraryScreen() {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const { data: groups, isLoading, isError, isFetching, refetch } = useListGroupsQuery();
  const [create, { isLoading: creating }] = useCreateGroupMutation();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const { org } = useWorkspace();
  const { data: emb } = useGetEmbeddingQuery({ orgId: org?.id ?? "" }, { skip: !org?.can_write });
  const [models, setModels] = useState<string[] | null>(null); // null = company default
  const chosen = models ?? (emb ? [emb.current] : []);

  function toggle(key: string) {
    const on = chosen.includes(key);
    if (on ? chosen.length <= 1 : chosen.length >= 5) return;
    setModels(on ? chosen.filter((k) => k !== key) : [...chosen, key]);
  }

  async function submit() {
    setError(null);
    const r = await create({ groupCreate: { name: name.trim(), embedding_models: models } });
    if ("error" in r) {
      setError(errorMessage(r.error));
      return;
    }
    setName("");
    setModels(null);
    navigation.navigate("Group", { groupId: r.data.id, name: r.data.name });
  }

  return (
    <ScrollView
      contentContainerStyle={{ padding: 16, gap: 16 }}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl refreshing={isFetching && !isLoading} onRefresh={() => void refetch()} />
      }
    >
      <View style={{ gap: 4 }}>
        <Text style={pageTitle}>Library</Text>
        <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
          Your folders and every document in them.
        </Text>
      </View>
      {org && (
        <View style={[card, { padding: 16, gap: 12 }]}>
          <TextField
            label={org.can_write ? "New folder" : "New private folder"}
            value={name}
            onChangeText={setName}
            placeholder="e.g. My notes"
            autoCapitalize="sentences"
          />
          {!org.can_write && (
            <Text style={{ fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant }}>
              For your own documents. Nobody else can see them, not even your admins.
            </Text>
          )}
          {emb && (
            <View style={{ gap: 4 }}>
              <Text style={{ fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant }}>
                Search models (1 to 5)
              </Text>
              {emb.options.map((o) => {
                const on = chosen.includes(o.key);
                return (
                  <Pressable
                    key={o.key}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: on }}
                    onPress={() => toggle(o.key)}
                    style={{
                      flexDirection: "row",
                      alignItems: "center",
                      gap: 8,
                      paddingVertical: 6,
                    }}
                  >
                    <Icon
                      name={on ? "check-box" : "check-box-outline-blank"}
                      size={22}
                      color={colors.primary}
                    />
                    <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
                      {o.source === "company" ? `${o.model} (company)` : o.model}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
          )}
          {error && <Notice tone="error">{error}</Notice>}
          <Button
            title="Create folder"
            icon="add"
            loading={creating}
            disabled={!name.trim()}
            onPress={submit}
            fullWidth
          />
        </View>
      )}
      {isError && <Notice tone="error">Could not load your library.</Notice>}
      {isLoading && <ActivityIndicator color={colors.primary} />}
      {groups?.length === 0 && (
        <EmptyState
          icon="folder-open"
          title="No folders yet"
          text="Create a folder to start adding documents."
        />
      )}
      {groups?.map((g) => (
        <Pressable
          key={g.id}
          accessibilityRole="button"
          onPress={() => navigation.navigate("Group", { groupId: g.id, name: g.name })}
          style={[card, { flexDirection: "row", alignItems: "center", gap: 12, padding: 16 }]}
        >
          <Icon name="folder" size={22} color={colors.primary} />
          <View style={{ flex: 1 }}>
            <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
              {g.name}
            </Text>
          </View>
          <Icon name="chevron-right" size={22} color={colors.outline} />
        </Pressable>
      ))}
    </ScrollView>
  );
}
