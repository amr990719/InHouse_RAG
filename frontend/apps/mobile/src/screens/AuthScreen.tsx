import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { SessionError } from "@inhouse/auth";
import { signedIn, useAppDispatch } from "@inhouse/store";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList } from "../navigation";
import { API_URL } from "../config";
import { sessionManager } from "../session";
import { Button, Notice, TextField, card, font, pageTitle } from "../ui";

type Props = NativeStackScreenProps<RootStackParamList, "SignIn" | "SignUp">;

export function AuthScreen({ route, navigation }: Props) {
  const isSignIn = route.name === "SignIn";
  const dispatch = useAppDispatch();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [signupOpen, setSignupOpen] = useState(false);

  useEffect(() => {
    fetch(`${API_URL}/api/v1/auth/config`)
      .then((r) => r.json() as Promise<{ allow_signup?: boolean }>)
      .then((b) => {
        setSignupOpen(b.allow_signup === true);
        if (b.allow_signup !== true && route.name === "SignUp") navigation.replace("SignIn");
      })
      .catch(() => navigation.replace("SignIn"));
  }, [route.name, navigation]);

  async function submit() {
    if (!isSignIn && password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const login = isSignIn
        ? sessionManager.signIn(email.trim(), password)
        : sessionManager.signUp(email.trim(), password);
      const user = await login;
      dispatch(signedIn(user));
    } catch (e) {
      setError(
        e instanceof SessionError ? e.message : "Could not reach the server. Please try again.",
      );
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <ScrollView
        contentContainerStyle={{ flexGrow: 1, justifyContent: "center", padding: 16 }}
        keyboardShouldPersistTaps="handled"
      >
        <View style={card}>
          <View
            style={{
              backgroundColor: colors.primary,
              borderBottomWidth: 2,
              borderBottomColor: colors.primaryContainer,
              paddingHorizontal: 24,
              paddingVertical: 16,
            }}
          >
            <Text style={{ fontFamily: font.headline, fontSize: 16, color: colors.onPrimary }}>
              inhouse
            </Text>
            <Text
              style={{
                fontFamily: font.semibold,
                fontSize: 9,
                letterSpacing: 1.8,
                color: "rgba(255,255,255,0.6)",
                textTransform: "uppercase",
              }}
            >
              Study with your documents
            </Text>
          </View>
          <View style={{ padding: 24, gap: 16 }}>
            <Text style={pageTitle}>{isSignIn ? "Sign in" : "Create account"}</Text>
            {error && <Notice tone="error">{error}</Notice>}
            <TextField
              label="Email"
              value={email}
              onChangeText={setEmail}
              keyboardType="email-address"
              autoComplete="email"
              textContentType="emailAddress"
            />
            <TextField
              label="Password"
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              autoComplete={isSignIn ? "current-password" : "new-password"}
              textContentType={isSignIn ? "password" : "newPassword"}
              hint={isSignIn ? undefined : "At least 8 characters."}
            />
            {!isSignIn && (
              <TextField
                label="Repeat password"
                value={confirm}
                onChangeText={setConfirm}
                secureTextEntry
                autoComplete="new-password"
                textContentType="newPassword"
              />
            )}
            <Button
              title={isSignIn ? "Sign in" : "Create account"}
              onPress={submit}
              loading={busy}
              disabled={!email || password.length < 8 || (!isSignIn && !confirm)}
              fullWidth
            />
            {(!isSignIn || signupOpen) && (
              <Pressable onPress={() => navigation.replace(isSignIn ? "SignUp" : "SignIn")}>
                <Text
                  style={{ fontFamily: font.body, fontSize: 14, color: colors.onSurfaceVariant }}
                >
                  {isSignIn ? "New here? " : "Already have an account? "}
                  <Text
                    style={{
                      fontFamily: font.semibold,
                      color: colors.primary,
                      textDecorationLine: "underline",
                    }}
                  >
                    {isSignIn ? "Create an account" : "Sign in"}
                  </Text>
                </Text>
              </Pressable>
            )}
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
