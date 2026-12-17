import { useState } from "react";
import { Switch, Text, View } from "react-native";
import {
  errorMessage,
  useAddModelMutation,
  useDeleteModelMutation,
  useGetEmbeddingQuery,
  usePutEmbeddingMutation,
  useWorkspace,
} from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import { Button, ChoiceField, Chip, Notice, TextField, card, font } from "../ui";

const small = { fontFamily: font.body, fontSize: 13, color: colors.onSurfaceVariant } as const;
type Provider = "openai" | "google" | "custom";

/** Company search (embedding) models, managed by admins on the Agents tab. */
export function SearchModelsSection() {
  const { org } = useWorkspace();
  const orgId = org?.id ?? "";
  const isAdmin = org?.role === "admin";
  const { data } = useGetEmbeddingQuery({ orgId }, { skip: !isAdmin });
  const [addModel, { isLoading: adding }] = useAddModelMutation();
  const [removeModel, { isLoading: removing }] = useDeleteModelMutation();
  const [putDefault, { isLoading: saving }] = usePutEmbeddingMutation();
  const [confirm, setConfirm] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [provider, setProvider] = useState<Provider>("openai");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!isAdmin || !data) return null;

  async function run(r: Promise<{ error?: unknown }>) {
    setError(null);
    const res = await r;
    if (res.error) setError(errorMessage(res.error));
    return !res.error;
  }

  async function submit() {
    const ok = await run(
      addModel({
        orgId,
        modelIn: {
          provider,
          model: model.trim(),
          api_key: apiKey.trim() || null,
          base_url: provider === "custom" ? baseUrl.trim() || null : null,
          consent: true,
        },
      }),
    );
    if (!ok) return;
    setApiKey("");
    setModel("");
    setBaseUrl("");
    setConsent(false);
    setOpen(false);
  }

  const providerLabel =
    provider === "openai" ? "OpenAI" : provider === "google" ? "Google" : "this endpoint";

  return (
    <View style={{ gap: 12 }}>
      <View style={{ gap: 4 }}>
        <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
          Search models
        </Text>
        <Text style={small}>
          Search models turn your documents into vectors so chat can find the right passages. Chat
          models only write the answer. OpenAI and Google offer both with one key; Claude and Grok
          have no search model, so chat with them still searches with a search model listed here.
        </Text>
      </View>
      <Button
        title="Add search model"
        icon={open ? "expand-less" : "add"}
        onPress={() => setOpen(!open)}
        fullWidth
      />
      {open && (
        <View style={[card, { padding: 16, gap: 12 }]}>
          <ChoiceField
            label="Type"
            value={provider === "custom" ? "custom" : "byok"}
            onChange={(v) => setProvider(v === "custom" ? "custom" : "openai")}
            options={[
              { value: "byok", label: "Provider API key" },
              { value: "custom", label: "Custom endpoint" },
            ]}
          />
          {provider !== "custom" ? (
            <ChoiceField
              label="Provider"
              value={provider}
              onChange={setProvider}
              options={[
                { value: "openai", label: "OpenAI (OpenAI)" },
                { value: "google", label: "Google (Gemini)" },
              ]}
            />
          ) : (
            <TextField
              label="Base URL"
              hint="Must start with https://"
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
            placeholder={`e.g. ${provider === "google" ? "gemini-embedding-001" : provider === "custom" ? "bge-m3" : "text-embedding-3-large"}`}
          />
          <TextField
            label="API key"
            value={apiKey}
            onChangeText={setApiKey}
            secureTextEntry
            autoComplete="off"
            autoCorrect={false}
            textContentType="none"
            spellCheck={false}
          />
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <Switch
              value={consent}
              onValueChange={setConsent}
              trackColor={{ true: colors.primary, false: colors.outlineVariant }}
            />
            <Text style={{ flex: 1, fontFamily: font.body, fontSize: 14, color: colors.onSurface }}>
              {`I confirm that document text may be sent to ${providerLabel} whenever documents are indexed or searched.`}
            </Text>
          </View>
          <Button
            title="Add"
            icon="add"
            loading={adding}
            disabled={!model.trim() || !consent || (provider === "custom" && !baseUrl.trim())}
            onPress={submit}
            fullWidth
          />
        </View>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {data.options.map((o) => (
        <View key={o.key} style={[card, { padding: 16, gap: 8 }]}>
          <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.primary }}>
            {o.model}
          </Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            <Chip tone={o.source === "company" ? "primary" : "neutral"}>
              {o.source === "company" ? "Your model" : "Platform"}
            </Chip>
            {o.key === data.current && (
              <Chip tone="success" icon="check-circle">
                Default for new groups
              </Chip>
            )}
          </View>
          <Text style={small}>{`${o.dimensions} dimensions`}</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {o.key !== data.current && (
              <Button
                title="Make default"
                variant="secondary"
                loading={saving}
                onPress={() => void run(putDefault({ orgId, embeddingIn: { key: o.key } }))}
              />
            )}
            {o.source === "company" && o.id && (
              <Button
                title="Remove"
                icon="delete"
                variant="secondary"
                onPress={() => setConfirm(confirm === o.key ? null : o.key)}
              />
            )}
          </View>
          {confirm === o.key && o.id && (
            <View style={{ gap: 8 }}>
              <Text style={small}>
                Removing a model does not delete documents. Groups that use it keep their vectors
                until you remove it from the group.
              </Text>
              <Button
                title="Confirm remove"
                variant="danger"
                loading={removing}
                onPress={async () => {
                  if (await run(removeModel({ orgId, modelId: o.id as string }))) setConfirm(null);
                }}
              />
            </View>
          )}
        </View>
      ))}
    </View>
  );
}
