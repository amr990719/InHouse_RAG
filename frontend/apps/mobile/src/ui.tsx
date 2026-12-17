import { MaterialIcons } from "@expo/vector-icons";
import type { ComponentProps, ReactNode } from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";
import { colors, layout } from "@inhouse/ui-tokens";

// Font family names registered in App.tsx (expo-google-fonts).
export const font = {
  headline: "Manrope_700Bold",
  headlineHeavy: "Manrope_800ExtraBold",
  body: "WorkSans_400Regular",
  medium: "WorkSans_500Medium",
  semibold: "WorkSans_600SemiBold",
} as const;

export type IconName = ComponentProps<typeof MaterialIcons>["name"];

export function Icon({
  name,
  size = 16,
  color = colors.onSurface,
}: {
  name: IconName;
  size?: number;
  color?: string;
}) {
  return <MaterialIcons name={name} size={size} color={color} />;
}

const buttonColors = {
  primary: { bg: colors.primary, fg: colors.onPrimary },
  secondary: { bg: colors.surfaceContainerLow, fg: colors.onSurfaceVariant },
  danger: { bg: colors.error, fg: colors.onError },
} as const;

export function Button({
  title,
  onPress,
  variant = "primary",
  icon,
  loading,
  disabled,
  fullWidth,
}: {
  title: string;
  onPress: () => void;
  variant?: keyof typeof buttonColors;
  icon?: IconName;
  loading?: boolean;
  disabled?: boolean;
  fullWidth?: boolean;
}) {
  const c = buttonColors[variant];
  const off = disabled || loading;
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={off}
      style={({ pressed }) => [
        s.button,
        { backgroundColor: c.bg, opacity: off ? 0.5 : pressed ? 0.85 : 1 },
        fullWidth && { alignSelf: "stretch" },
      ]}
    >
      {loading ? (
        <ActivityIndicator size="small" color={c.fg} />
      ) : (
        icon && <Icon name={icon} color={c.fg} />
      )}
      <Text style={[s.buttonText, { color: c.fg }]}>{title}</Text>
    </Pressable>
  );
}

export function TextField({
  label,
  hint,
  ...props
}: TextInputProps & { label: string; hint?: string }) {
  return (
    <View style={{ gap: 4 }}>
      <Text style={s.label}>{label}</Text>
      <TextInput
        placeholderTextColor={colors.outline}
        autoCapitalize="none"
        autoCorrect={false}
        style={s.input}
        {...props}
      />
      {hint && <Text style={s.hint}>{hint}</Text>}
    </View>
  );
}

/** Replaces a <select>: all options visible, one selected. */
export function ChoiceField<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <View style={{ gap: 4 }}>
      <Text style={s.label}>{label}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {options.map((o) => {
          const on = o.value === value;
          return (
            <Pressable
              key={o.value}
              accessibilityRole="radio"
              accessibilityState={{ selected: on }}
              onPress={() => onChange(o.value)}
              style={[
                s.choice,
                on && { backgroundColor: colors.primary, borderColor: colors.primary },
              ]}
            >
              <Text style={[s.choiceText, on && { color: colors.onPrimary }]}>{o.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const chipTones = {
  neutral: { bg: colors.surfaceContainer, fg: colors.onSurfaceVariant },
  primary: { bg: colors.primaryFixed, fg: colors.onPrimaryFixed },
  success: { bg: colors.successContainer, fg: colors.onSuccessContainer },
  error: { bg: colors.errorContainer, fg: colors.onErrorContainer },
  warning: { bg: colors.warningContainer, fg: colors.onWarningContainer },
} as const;

export function Chip({
  tone = "neutral",
  icon,
  children,
}: {
  tone?: keyof typeof chipTones;
  icon?: IconName;
  children: string;
}) {
  const c = chipTones[tone];
  return (
    <View style={[s.chip, { backgroundColor: c.bg }]}>
      {icon && <Icon name={icon} size={12} color={c.fg} />}
      <Text style={[s.chipText, { color: c.fg }]}>{children}</Text>
    </View>
  );
}

export function Notice({ tone, children }: { tone: "error" | "success"; children: ReactNode }) {
  const c = tone === "error" ? chipTones.error : chipTones.success;
  const border = tone === "error" ? colors.error : colors.success;
  return (
    <View
      accessibilityRole="alert"
      style={[s.notice, { backgroundColor: c.bg, borderColor: border }]}
    >
      <Text style={{ color: c.fg, fontFamily: font.body, fontSize: 14 }}>{children}</Text>
    </View>
  );
}

export function EmptyState({ icon, title, text }: { icon: IconName; title: string; text: string }) {
  return (
    <View style={s.empty}>
      <Icon name={icon} size={56} color={colors.outline} />
      <Text style={s.emptyTitle}>{title}</Text>
      <Text style={s.hint}>{text}</Text>
    </View>
  );
}

export const card = {
  backgroundColor: colors.surface,
  borderWidth: 1,
  borderColor: colors.outlineVariant,
} as const;

export const pageTitle = {
  fontFamily: font.headlineHeavy,
  fontSize: 28,
  color: colors.primary,
} as const;

const s = StyleSheet.create({
  button: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingHorizontal: 20,
    paddingVertical: 11,
    minHeight: 44,
  },
  buttonText: { fontFamily: font.headline, fontSize: 14 },
  label: {
    fontFamily: font.semibold,
    fontSize: 11,
    letterSpacing: 1.6,
    textTransform: "uppercase",
    color: colors.onSurfaceVariant,
  },
  input: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    backgroundColor: colors.surfaceContainerLowest,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontFamily: font.body,
    fontSize: 15,
    color: colors.onSurface,
    minHeight: 44,
  },
  hint: { fontFamily: font.body, fontSize: 12, color: colors.onSurfaceVariant },
  choice: {
    borderWidth: 1,
    borderColor: colors.outlineVariant,
    backgroundColor: colors.surfaceContainerLowest,
    paddingHorizontal: 12,
    paddingVertical: 9,
  },
  choiceText: { fontFamily: font.medium, fontSize: 13, color: colors.onSurface },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 10,
    paddingVertical: 2,
  },
  chipText: { fontFamily: font.headline, fontSize: 12 },
  notice: { borderWidth: 1, paddingHorizontal: 12, paddingVertical: 8 },
  empty: { ...card, alignItems: "center", gap: 8, padding: 48 },
  emptyTitle: { fontFamily: font.headline, fontSize: 18, color: colors.primary },
});

export { layout };
