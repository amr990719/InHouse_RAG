import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import * as DocumentPicker from "expo-document-picker";
import { File } from "expo-file-system";
import { useState } from "react";
import { ActivityIndicator, ScrollView, Text, View } from "react-native";
import {
  errorMessage,
  useDeleteDocumentMutation,
  useDeleteGroupMutation,
  useListDocumentsQuery,
  useListGroupsQuery,
  useUploadFileMutation,
  type DocumentOut,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import { GroupModels } from "../components/GroupModels";
import type { RootStackParamList } from "../navigation";
import { Button, Chip, EmptyState, Notice, card, font, type IconName } from "../ui";

const STATUS: Record<
  DocumentOut["status"],
  { label: string; tone: "neutral" | "primary" | "success" | "error"; icon: IconName }
> = {
  uploaded: { label: "Queued", tone: "neutral", icon: "schedule" },
  processing: { label: "Indexing", tone: "primary", icon: "sync" },
  indexed: { label: "Ready", tone: "success", icon: "check-circle" },
  failed: { label: "Failed", tone: "error", icon: "error" },
  deleting: { label: "Deleting", tone: "neutral", icon: "delete" },
  deleted: { label: "Deleted", tone: "neutral", icon: "delete" },
};

const PENDING = new Set<DocumentOut["status"]>(["uploaded", "processing", "deleting"]);

function size(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function GroupScreen({
  route,
  navigation,
}: NativeStackScreenProps<RootStackParamList, "Group">) {
  const { groupId } = route.params;
  const [poll, setPoll] = useState(0);
  const { data: groups } = useListGroupsQuery();
  const group = groups?.find((g) => g.id === groupId);
  const canWrite = group ? group.my_access === "write" : false;
  const canManage = canWrite;
  const { data: docs, isLoading } = useListDocumentsQuery({ groupId }, { pollingInterval: poll });
  const [upload, { isLoading: uploading }] = useUploadFileMutation();
  const [remove] = useDeleteDocumentMutation();
  const [removeGroup, { isLoading: removingGroup }] = useDeleteGroupMutation();
  const [error, setError] = useState<string | null>(null);
  const [confirmGroup, setConfirmGroup] = useState(false);

  const pending = docs?.some((d) => PENDING.has(d.status)) ?? false;
  if (pending !== poll > 0) setPoll(pending ? 2500 : 0);

  async function pick() {
    setError(null);
    const result = await DocumentPicker.getDocumentAsync({
      type: ["application/pdf", "text/plain", "text/markdown"],
      multiple: true,
      copyToCacheDirectory: true,
    });
    if (result.canceled) return;
    for (const asset of result.assets) {
      const form = new FormData();
      // Expo's fetch cannot send React Native's { uri, name, type } files. It accepts any object with
      // name, type and bytes(), so the file is read from disk when the request is built.
      const file = new File(asset.uri);
      form.append("file", {
        name: asset.name,
        type: asset.mimeType ?? "application/octet-stream",
        bytes: () => file.bytes(),
      } as unknown as Blob);
      const r = await upload({ groupId, form });
      if ("error" in r) setError(`${asset.name}: ${errorMessage(r.error)}`);
    }
  }

  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 16 }}>
      {canWrite && (
        <>
          <Button
            title="Upload documents"
            icon="upload-file"
            loading={uploading}
            onPress={pick}
            fullWidth
          />
          <Text style={{ fontFamily: font.body, fontSize: 12, color: colors.onSurfaceVariant }}>
            PDF, .txt and .md files up to 20 MB.
          </Text>
        </>
      )}
      <GroupModels groupId={groupId} canManage={canManage} />
      {error && <Notice tone="error">{error}</Notice>}
      {isLoading && <ActivityIndicator color={colors.primary} />}
      {docs?.length === 0 && (
        <EmptyState
          icon="description"
          title="No documents yet"
          text="Upload a file to start asking questions about it."
        />
      )}
      {docs?.map((d) => {
        const s = STATUS[d.status];
        return (
          <View key={d.id} style={card}>
            <View style={{ padding: 16, gap: 8 }}>
              <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
                {d.filename}
              </Text>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                <Chip tone={s.tone} icon={s.icon}>
                  {s.label}
                </Chip>
                <Text
                  style={{ fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant }}
                >
                  {size(d.size_bytes)}
                </Text>
              </View>
              {d.error && <Notice tone="error">{d.error}</Notice>}
              {canWrite && (
                <Button
                  title="Delete"
                  icon="delete"
                  variant="secondary"
                  disabled={d.status === "deleting"}
                  onPress={() => void remove({ documentId: d.id })}
                  fullWidth
                />
              )}
            </View>
          </View>
        );
      })}
      {canManage && (
        <View style={{ gap: 8, marginTop: 8 }}>
          <Button
            title="Delete group"
            icon="delete"
            variant="secondary"
            onPress={() => setConfirmGroup(!confirmGroup)}
            fullWidth
          />
          {confirmGroup && (
            <View style={[card, { padding: 16, gap: 12 }]}>
              <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
                Delete this group and all of its documents?
              </Text>
              <Button
                title="Confirm delete"
                variant="danger"
                loading={removingGroup}
                onPress={async () => {
                  await removeGroup({ groupId });
                  navigation.goBack();
                }}
                fullWidth
              />
            </View>
          )}
        </View>
      )}
    </ScrollView>
  );
}
