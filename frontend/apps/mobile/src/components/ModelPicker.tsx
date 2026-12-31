import { useState } from "react";
import { Modal, Pressable, ScrollView, Text, View } from "react-native";
import { defaultModel, hostedModels, modelLabel, type AgentOut } from "@inhouse/api-client";
import { colors } from "@inhouse/ui-tokens";
import { Icon, card, font } from "../ui";

/** The model chip in the message box. The platform's hosted model is the default when there is one,
 * else the built-in local model; neither needs a user key. */
export function ModelPicker({
  agents,
  value,
  onChange,
  disabled,
}: {
  agents: AgentOut[];
  value: string | null;
  onChange: (agentId: string) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const fallback = defaultModel(agents);
  const external = agents.filter((a) => !a.is_platform && !a.egress_blocked);
  const current = agents.find((a) => a.id === value && !a.egress_blocked) ?? fallback;

  return (
    <>
      <Pressable
        accessibilityRole="button"
        disabled={disabled}
        onPress={() => setOpen(true)}
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 6,
          flexShrink: 1,
          borderWidth: 1,
          borderColor: colors.outlineVariant,
          backgroundColor: colors.surfaceContainerLowest,
          paddingHorizontal: 10,
          paddingVertical: 8,
          opacity: disabled ? 0.5 : 1,
        }}
      >
        <Icon name="smart-toy" color={colors.onSurfaceVariant} />
        <Text
          numberOfLines={1}
          style={{
            flexShrink: 1,
            fontFamily: font.semibold,
            fontSize: 13,
            color: colors.onSurfaceVariant,
          }}
        >
          {current ? modelLabel(current) : "Choose a model"}
        </Text>
        <Icon name="expand-more" color={colors.onSurfaceVariant} />
      </Pressable>
      <ModelSheet
        visible={open}
        onClose={() => setOpen(false)}
        builtIns={agents.filter((a) => a.is_platform && a.kind === "local")}
        hosted={hostedModels(agents)}
        external={external}
        selectedId={current?.id ?? null}
        onPick={(id) => {
          onChange(id);
          setOpen(false);
        }}
      />
    </>
  );
}

function ModelSheet({
  visible,
  onClose,
  builtIns,
  hosted,
  external,
  selectedId,
  onPick,
}: {
  visible: boolean;
  onClose: () => void;
  builtIns: AgentOut[];
  hosted: AgentOut[];
  external: AgentOut[];
  selectedId: string | null;
  onPick: (id: string) => void;
}) {
  function close() {
    onClose();
  }

  const row = (a: AgentOut) => (
    <Pressable
      key={a.id}
      accessibilityRole="radio"
      accessibilityState={{ selected: a.id === selectedId }}
      onPress={() => onPick(a.id)}
      style={{
        flexDirection: "row",
        alignItems: "center",
        gap: 10,
        paddingVertical: 12,
        paddingHorizontal: 12,
        backgroundColor: a.id === selectedId ? colors.primaryFixed : undefined,
      }}
    >
      <Icon
        name={a.id === selectedId ? "check" : "radio-button-unchecked"}
        color={colors.outline}
      />
      <Text
        style={{
          flex: 1,
          fontFamily: a.id === selectedId ? font.headline : font.body,
          fontSize: 15,
          color: colors.onSurface,
        }}
      >
        {modelLabel(a)}
      </Text>
      {a.key_last4 && (
        <Text style={{ fontFamily: font.body, fontSize: 12, color: colors.outline }}>
          •••• {a.key_last4}
        </Text>
      )}
    </Pressable>
  );
  const label = {
    fontFamily: font.semibold,
    fontSize: 11,
    letterSpacing: 1.6,
    textTransform: "uppercase",
    color: colors.onSurfaceVariant,
    padding: 12,
    paddingBottom: 4,
  } as const;

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={close}>
      <Pressable
        style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.4)", justifyContent: "flex-end" }}
        onPress={close}
      >
        <Pressable
          onPress={() => undefined}
          style={[card, { maxHeight: "85%", paddingBottom: 24 }]}
        >
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "space-between",
              backgroundColor: colors.primary,
              padding: 14,
            }}
          >
            <Text style={{ fontFamily: font.headline, fontSize: 17, color: colors.onPrimary }}>
              Choose a model
            </Text>
            <Pressable accessibilityLabel="Close" onPress={close}>
              <Icon name="close" size={22} color={colors.onPrimary} />
            </Pressable>
          </View>
          <ScrollView keyboardShouldPersistTaps="handled">
            <Text style={label}>Built-in · free, runs locally</Text>
            {builtIns.map(row)}
            {hosted.length > 0 && <Text style={label}>Platform · paid in credits</Text>}
            {hosted.map(row)}
            {external.length > 0 && <Text style={label}>Your external models</Text>}
            {external.map(row)}
            <Text
              style={{
                fontFamily: font.body,
                fontSize: 13,
                color: colors.onSurfaceVariant,
                padding: 12,
              }}
            >
              Add or manage models in the Agents tab.
            </Text>
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  );
}
