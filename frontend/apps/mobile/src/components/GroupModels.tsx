import { useState } from "react";
import { Text, View } from "react-native";
import {
  errorMessage,
  useAddGroupModelMutation,
  useGetGroupEmbeddingsQuery,
  useReindexGroupMutation,
  useRemoveGroupModelMutation,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import { Button, ChoiceField, Chip, Notice, card, font } from "../ui";

const small = { fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant } as const;

/** The search models of one note group: status for everyone, changes for admins. */
export function GroupModels({ groupId, canManage }: { groupId: string; canManage: boolean }) {
  const [poll, setPoll] = useState(0);
  const [pick, setPick] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { data } = useGetGroupEmbeddingsQuery({ groupId }, { pollingInterval: poll });
  const [add, { isLoading: adding }] = useAddGroupModelMutation();
  const [removeModel, { isLoading: removing }] = useRemoveGroupModelMutation();
  const [reindex, { isLoading: retrying }] = useReindexGroupMutation();
  const [info, setInfo] = useState<string | null>(null);
  if (!data) return null;

  const building = data.models.some((m) => m.status === "building");
  if (building !== poll > 0) setPoll(building ? 3000 : 0);

  async function run(r: Promise<{ error?: unknown }>) {
    setError(null);
    setInfo(null);
    const res = await r;
    if (res.error) setError(errorMessage(res.error));
    return !res.error;
  }
  const selected = data.available.some((a) => a.key === pick)
    ? pick
    : (data.available[0]?.key ?? "");

  return (
    <View style={[card, { padding: 16, gap: 12 }]}>
      <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
        Search models
      </Text>
      {canManage && (
        <Button
          title="Reindex group"
          icon="sync"
          variant="secondary"
          loading={retrying}
          disabled={retrying}
          onPress={async () => {
            if (await run(reindex({ groupId }))) setInfo("Reindexing started.");
          }}
        />
      )}
      {info && <Notice tone="success">{info}</Notice>}
      {data.models.map((m) => (
        <View key={m.key} style={{ gap: 6 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
              {m.model}
            </Text>
            {m.status === "ready" && (
              <Chip tone="success" icon="check-circle">
                Ready
              </Chip>
            )}
            {m.status === "building" && (
              <Chip tone="primary" icon="sync">{`Building ${m.indexed}/${m.total}`}</Chip>
            )}
            {m.status === "failed" && (
              <Chip tone="error" icon="error">
                Failed
              </Chip>
            )}
          </View>
          {m.status === "failed" && m.error && <Notice tone="error">{m.error}</Notice>}
          {canManage && (
            <View style={{ flexDirection: "row", gap: 8 }}>
              {m.status === "failed" && (
                <Button
                  title="Retry"
                  icon="sync"
                  variant="secondary"
                  loading={retrying}
                  onPress={() => void run(reindex({ groupId }))}
                />
              )}
              <Button
                title="Remove"
                icon="delete"
                variant="secondary"
                disabled={data.models.length <= 1}
                onPress={() => setConfirm(confirm === m.key ? null : m.key)}
              />
            </View>
          )}
          {confirm === m.key && (
            <View style={{ gap: 8 }}>
              <Text style={small}>
                This deletes this group's search data for this model. Documents stay.
              </Text>
              <Button
                title="Confirm remove"
                variant="danger"
                loading={removing}
                onPress={async () => {
                  if (await run(removeModel({ groupId, key: m.key }))) setConfirm(null);
                }}
              />
            </View>
          )}
        </View>
      ))}
      {canManage ? (
        <>
          {data.available.length > 0 && (
            <>
              <ChoiceField
                label="Add model"
                value={selected}
                onChange={setPick}
                options={data.available.map((a) => ({
                  value: a.key,
                  label: a.source === "company" ? `${a.model} (company)` : a.model,
                }))}
              />
              <Button
                title="Add"
                icon="add"
                loading={adding}
                onPress={() => void run(add({ groupId, groupModelIn: { key: selected } }))}
              />
            </>
          )}
          {data.available.length === 0 && (
            <Text style={small}>
              No other search models yet. Add one in the Agents tab (Search models). Chat models
              such as Claude need no indexing.
            </Text>
          )}
        </>
      ) : (
        <Text style={small}>Your admin manages search models.</Text>
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </View>
  );
}
