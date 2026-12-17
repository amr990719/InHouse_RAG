import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, Switch, Text, View } from "react-native";
import {
  EXTERNAL_PROVIDERS,
  errorMessage,
  useCreateAgentMutation,
  useMeQuery,
  useWorkspace,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList } from "../navigation";
import { Button, ChoiceField, Notice, TextField, card, font, pageTitle } from "../ui";

const providerName = (id: string) => EXTERNAL_PROVIDERS.find((p) => p.id === id)?.name ?? id;

const PROVIDERS = EXTERNAL_PROVIDERS.map((p) => ({ value: p.id, label: p.name }));

export function AddAgentScreen({
  navigation,
}: NativeStackScreenProps<RootStackParamList, "AddAgent">) {
  const [create, { isLoading }] = useCreateAgentMutation();
  const { org } = useWorkspace();
  const me = useMeQuery();
  const canShare = org !== null && org.role !== "member";
  // A company has no personal agents (backend 403): its admins always add to the workspace.
  const company = canShare && org !== null && org.id !== me.data?.id;
  const [consent, setConsent] = useState(false);
  const [shareWith, setShareWith] = useState("");
  const [kind, setKind] = useState<"byok" | "custom_endpoint">("byok");
  const [provider, setProvider] = useState("openai");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [isDefault, setIsDefault] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setError(null);
    const result = await create({
      agentCreate: {
        kind,
        provider: kind === "byok" ? provider : "custom",
        model: model.trim(),
        api_key: apiKey.trim(),
        base_url: kind === "custom_endpoint" ? baseUrl.trim() : null,
        is_default: isDefault,
        consent: needsConsent ? true : undefined,
        org_id: (company ? org?.id : shareWith) || null,
      },
    });
    if ("error" in result) {
      setError(errorMessage(result.error));
      return;
    }
    setApiKey(""); // the key must not linger in memory state
    navigation.goBack();
  }

  const needsConsent = company && kind === "byok";
  const ready =
    model.trim() &&
    apiKey.trim() &&
    (kind === "byok" || baseUrl.trim()) &&
    (!needsConsent || consent);

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <ScrollView contentContainerStyle={{ padding: 16 }} keyboardShouldPersistTaps="handled">
        <View style={[card, { padding: 20, gap: 16 }]}>
          <Text style={pageTitle}>Add an agent</Text>
          <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}>
            Your key is tested once, then stored encrypted. It is never shown again, only its last 4
            characters.
          </Text>
          {error && <Notice tone="error">{error}</Notice>}
          <ChoiceField
            label="Type"
            value={kind}
            onChange={setKind}
            options={[
              { value: "byok", label: "Provider API key" },
              { value: "custom_endpoint", label: "Custom endpoint" },
            ]}
          />
          {kind === "byok" ? (
            <ChoiceField
              label="Provider"
              value={provider}
              onChange={setProvider}
              options={PROVIDERS}
            />
          ) : (
            <TextField
              label="Base URL"
              value={baseUrl}
              onChangeText={setBaseUrl}
              placeholder="https://llm.example.org/v1"
              keyboardType="url"
            />
          )}
          <TextField
            label="Model"
            value={model}
            onChangeText={setModel}
            placeholder="e.g. gpt-4o-mini"
          />
          <TextField
            label="API key"
            value={apiKey}
            onChangeText={setApiKey}
            secureTextEntry
            autoComplete="off"
            textContentType="none"
            spellCheck={false}
          />
          {needsConsent && (
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <Switch
                value={consent}
                onValueChange={setConsent}
                trackColor={{ true: colors.primary, false: colors.outlineVariant }}
              />
              <Text
                style={{ flex: 1, fontFamily: font.body, fontSize: 14, color: colors.onSurface }}
              >
                {`I confirm that document excerpts and questions may be sent to ${providerName(provider)} with this key.`}
              </Text>
            </View>
          )}
          {canShare && org && !company && (
            <ChoiceField
              label="Share with"
              value={shareWith}
              onChange={setShareWith}
              options={[
                { value: "", label: "Only me" },
                { value: org.id, label: "Everyone in my workspace" },
              ]}
            />
          )}
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <Switch
              value={isDefault}
              onValueChange={setIsDefault}
              trackColor={{ true: colors.primary, false: colors.outlineVariant }}
            />
            <Text style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
              Use as my default agent
            </Text>
          </View>
          <Button
            title="Add"
            icon="add"
            onPress={submit}
            loading={isLoading}
            disabled={!ready}
            fullWidth
          />
          <Button
            title="Cancel"
            variant="secondary"
            onPress={() => navigation.goBack()}
            fullWidth
          />
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
