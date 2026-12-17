import { useNavigation } from "@react-navigation/native";
import type { NativeStackNavigationProp } from "@react-navigation/native-stack";
import { useState } from "react";
import { ActivityIndicator, RefreshControl, ScrollView, Text, View } from "react-native";
import {
  errorMessage,
  useDeleteAgentMutation,
  useListAgentsQuery,
  usePutEgressPolicyMutation,
  useWorkspace,
  useTestAgentMutation,
  useUpdateAgentMutation,
  type AgentOut,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList } from "../navigation";
import { SearchModelsSection } from "../components/SearchModelsSection";
import { Button, Chip, EmptyState, Notice, TextField, card, font, pageTitle } from "../ui";

const KIND_LABEL: Record<AgentOut["kind"], string> = {
  local: "Local",
  managed: "Platform",
  byok: "Your key",
  custom_endpoint: "Custom endpoint",
  platform_gpu: "Platform GPU",
};

export function AgentsScreen() {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const { data: agents, isLoading, isError, isFetching, refetch } = useListAgentsQuery();

  return (
    <ScrollView
      contentContainerStyle={{ padding: 16, gap: 16 }}
      refreshControl={
        <RefreshControl refreshing={isFetching && !isLoading} onRefresh={() => void refetch()} />
      }
    >
      <View style={{ gap: 4 }}>
        <Text style={pageTitle}>Agents</Text>
        <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
          Choose which model answers your questions. Bring your own key or use the platform agent.
        </Text>
      </View>
      <Button
        title="Add agent"
        icon="add"
        onPress={() => navigation.navigate("AddAgent")}
        fullWidth
      />
      {isError && <Notice tone="error">Could not load your agents.</Notice>}
      {isLoading && <ActivityIndicator color={colors.primary} />}
      {agents?.length === 0 && (
        <EmptyState
          icon="smart-toy"
          title="No agents yet"
          text="Add a provider key to get started."
        />
      )}
      {agents?.map((a) => (
        <AgentCard key={a.id} agent={a} />
      ))}
      <SearchModelsSection />
    </ScrollView>
  );
}

function AgentCard({ agent }: { agent: AgentOut }) {
  const [test, { isLoading: testing }] = useTestAgentMutation();
  const [update, { isLoading: updating }] = useUpdateAgentMutation();
  const [remove, { isLoading: removing }] = useDeleteAgentMutation();
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [panel, setPanel] = useState<"none" | "rotate" | "delete">("none");
  const [newKey, setNewKey] = useState("");
  const { org } = useWorkspace();
  const [putPolicy, { isLoading: allowing }] = usePutEgressPolicyMutation();
  const [askAllow, setAskAllow] = useState(false);

  async function allowExternal() {
    if (!org) return;
    const r = await putPolicy({ orgId: org.id, egressPolicyIn: { policy: "any" } });
    if ("error" in r) setResult({ ok: false, text: errorMessage(r.error) });
    else setAskAllow(false);
  }

  async function runTest() {
    setResult(null);
    const r = await test({ agentId: agent.id });
    setResult(
      "error" in r
        ? { ok: false, text: errorMessage(r.error) }
        : { ok: r.data.ok, text: r.data.ok ? "Connection works." : r.data.detail },
    );
  }

  async function rotate() {
    const r = await update({ agentId: agent.id, agentUpdate: { api_key: newKey.trim() } });
    if ("error" in r) {
      setResult({ ok: false, text: errorMessage(r.error) });
      return;
    }
    setNewKey("");
    setPanel("none");
    setResult({ ok: true, text: "Key replaced." });
  }

  return (
    <View style={card}>
      <View style={{ padding: 16, gap: 8 }}>
        <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
          {agent.model}
        </Text>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          <Chip tone={agent.is_platform ? "neutral" : "primary"}>{KIND_LABEL[agent.kind]}</Chip>
          {agent.org_id && (
            <Chip tone="neutral" icon="groups">
              Shared
            </Chip>
          )}
          {agent.egress_blocked && (
            <Chip tone="warning" icon="warning">
              Blocked by company policy
            </Chip>
          )}
          {agent.is_default && (
            <Chip tone="success" icon="check-circle">
              Default
            </Chip>
          )}
        </View>
        <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
          {[agent.provider, agent.base_url, agent.key_last4 && `•••• ${agent.key_last4}`]
            .filter(Boolean)
            .join("  ·  ")}
        </Text>
        {agent.last_verified_at && (
          <Text style={{ fontFamily: font.body, fontSize: 12, color: colors.onSurfaceVariant }}>
            Verified {new Date(agent.last_verified_at).toLocaleDateString("en")}
          </Text>
        )}
        <View style={{ gap: 8, marginTop: 4 }}>
          <Button
            title="Test connection"
            icon="wifi-tethering"
            variant="secondary"
            loading={testing}
            onPress={runTest}
            fullWidth
          />
          {!agent.is_platform && (
            <>
              {!agent.is_default && (
                <Button
                  title="Make default"
                  icon="star"
                  variant="secondary"
                  loading={updating}
                  onPress={() => update({ agentId: agent.id, agentUpdate: { is_default: true } })}
                  fullWidth
                />
              )}
              <Button
                title="Replace key"
                icon="vpn-key"
                variant="secondary"
                onPress={() => setPanel(panel === "rotate" ? "none" : "rotate")}
                fullWidth
              />
              <Button
                title="Delete"
                icon="delete"
                variant="secondary"
                onPress={() => setPanel(panel === "delete" ? "none" : "delete")}
                fullWidth
              />
            </>
          )}
        </View>
        {agent.egress_blocked &&
          (org?.role === "admin" ? (
            askAllow ? (
              <View style={{ gap: 8 }}>
                <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
                  Allowing external providers sends document excerpts and questions to the provider.
                  Allow?
                </Text>
                <Button title="Allow" loading={allowing} onPress={allowExternal} fullWidth />
                <Button
                  title="Cancel"
                  variant="secondary"
                  onPress={() => setAskAllow(false)}
                  fullWidth
                />
              </View>
            ) : (
              <Button
                title="Allow external models"
                variant="secondary"
                onPress={() => setAskAllow(true)}
                fullWidth
              />
            )
          ) : (
            <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
              Ask your admin to allow external models.
            </Text>
          ))}
        {result && <Notice tone={result.ok ? "success" : "error"}>{result.text}</Notice>}
      </View>
      {panel === "rotate" && (
        <View
          style={{
            gap: 12,
            padding: 16,
            backgroundColor: colors.surfaceContainerLow,
            borderTopWidth: 1,
            borderTopColor: colors.outlineVariant,
          }}
        >
          <TextField
            label="New API key"
            value={newKey}
            onChangeText={setNewKey}
            secureTextEntry
            autoComplete="off"
            textContentType="none"
          />
          <Button
            title="Replace"
            loading={updating}
            disabled={!newKey.trim()}
            onPress={rotate}
            fullWidth
          />
        </View>
      )}
      {panel === "delete" && (
        <View
          style={{
            gap: 12,
            padding: 16,
            backgroundColor: colors.surfaceContainerLow,
            borderTopWidth: 1,
            borderTopColor: colors.outlineVariant,
          }}
        >
          <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
            Delete this agent and its stored key?
          </Text>
          <Button
            title="Confirm delete"
            variant="danger"
            loading={removing}
            onPress={() => remove({ agentId: agent.id })}
            fullWidth
          />
          <Button title="Keep" variant="secondary" onPress={() => setPanel("none")} fullWidth />
        </View>
      )}
    </View>
  );
}
