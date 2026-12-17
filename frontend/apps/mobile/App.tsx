import { Manrope_700Bold, Manrope_800ExtraBold } from "@expo-google-fonts/manrope";
import {
  WorkSans_400Regular,
  WorkSans_500Medium,
  WorkSans_600SemiBold,
  useFonts,
} from "@expo-google-fonts/work-sans";
import { createBottomTabNavigator } from "@react-navigation/bottom-tabs";
import { DefaultTheme, NavigationContainer } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { Provider } from "react-redux";
import { api } from "@inhouse/api-client";
import {
  makeStore,
  signedIn,
  signedOut,
  useAppDispatch,
  useAppSelector,
  type AppStore,
} from "@inhouse/store";
import { colors } from "@inhouse/ui-tokens";
import type { RootStackParamList, TabParamList } from "./src/navigation";
import { AddAgentScreen } from "./src/screens/AddAgentScreen";
import { AgentsScreen } from "./src/screens/AgentsScreen";
import { AuthScreen } from "./src/screens/AuthScreen";
import { ChatListScreen } from "./src/screens/ChatListScreen";
import { ChatRoomScreen } from "./src/screens/ChatRoomScreen";
import { GroupScreen } from "./src/screens/GroupScreen";
import { LibraryScreen } from "./src/screens/LibraryScreen";
import { sessionManager, setupApiClient } from "./src/session";
import { Icon, font, type IconName } from "./src/ui";

const Stack = createNativeStackNavigator<RootStackParamList>();
const Tabs = createBottomTabNavigator<TabParamList>();

const navTheme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    background: colors.surfaceContainerLow,
    card: colors.primary,
    text: colors.onPrimary,
    border: colors.primaryContainer,
    primary: colors.onPrimary,
  },
};

const headerOptions = {
  headerStyle: { backgroundColor: colors.primary },
  headerTintColor: colors.onPrimary,
  headerTitleStyle: { fontFamily: font.headline },
  contentStyle: { backgroundColor: colors.surfaceContainerLow },
} as const;

const TAB_ICONS: Record<keyof TabParamList, IconName> = {
  Library: "folder-open",
  Chat: "chat",
  Agents: "smart-toy",
};

function MainTabs({ onSignOut }: { onSignOut: () => void }) {
  return (
    <Tabs.Navigator
      screenOptions={({ route }) => ({
        headerStyle: { backgroundColor: colors.primary },
        headerTintColor: colors.onPrimary,
        headerTitle: "inhouse",
        headerTitleStyle: { fontFamily: font.headline },
        sceneStyle: { backgroundColor: colors.surfaceContainerLow },
        tabBarStyle: { backgroundColor: colors.primary, borderTopColor: colors.primaryContainer },
        tabBarActiveTintColor: colors.onPrimary,
        tabBarInactiveTintColor: "rgba(255,255,255,0.55)",
        tabBarLabelStyle: { fontFamily: font.medium },
        tabBarIcon: ({ color }) => <Icon name={TAB_ICONS[route.name]} size={22} color={color} />,
        headerRight: () => (
          <Pressable
            onPress={onSignOut}
            accessibilityRole="button"
            style={{ flexDirection: "row", alignItems: "center", gap: 6, marginRight: 16 }}
          >
            <Icon name="logout" color={colors.onPrimary} />
            <Text style={{ color: colors.onPrimary, fontFamily: font.medium }}>Sign out</Text>
          </Pressable>
        ),
      })}
    >
      <Tabs.Screen name="Library" component={LibraryScreen} />
      <Tabs.Screen name="Chat" component={ChatListScreen} />
      <Tabs.Screen name="Agents" component={AgentsScreen} />
    </Tabs.Navigator>
  );
}

function Root() {
  const dispatch = useAppDispatch();
  const user = useAppSelector((s) => s.session.user);
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    const expire = () => {
      dispatch(signedOut());
      dispatch(api.util.resetApiState());
    };
    setupApiClient(expire);
    sessionManager
      .restore()
      .then((u) => u && dispatch(signedIn(u)))
      .finally(() => setBooting(false));
  }, [dispatch]);

  async function signOut() {
    await sessionManager.signOut();
    dispatch(signedOut());
    dispatch(api.util.resetApiState());
  }

  if (booting) {
    return (
      <View
        style={{
          flex: 1,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: colors.background,
        }}
      >
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }

  return (
    <NavigationContainer theme={navTheme}>
      <Stack.Navigator screenOptions={headerOptions}>
        {user ? (
          <>
            <Stack.Screen name="Main" options={{ headerShown: false }}>
              {() => <MainTabs onSignOut={signOut} />}
            </Stack.Screen>
            <Stack.Screen
              name="AddAgent"
              component={AddAgentScreen}
              options={{ title: "Add agent" }}
            />
            <Stack.Screen
              name="ChatRoom"
              component={ChatRoomScreen}
              options={({ route }) => ({ title: route.params.title })}
            />
            <Stack.Screen
              name="Group"
              component={GroupScreen}
              options={({ route }) => ({ title: route.params.name })}
            />
          </>
        ) : (
          <>
            <Stack.Screen name="SignIn" component={AuthScreen} options={{ headerShown: false }} />
            <Stack.Screen name="SignUp" component={AuthScreen} options={{ headerShown: false }} />
          </>
        )}
      </Stack.Navigator>
    </NavigationContainer>
  );
}

export default function App() {
  const [fontsLoaded] = useFonts({
    Manrope_700Bold,
    Manrope_800ExtraBold,
    WorkSans_400Regular,
    WorkSans_500Medium,
    WorkSans_600SemiBold,
  });
  const store = useRef<AppStore>(undefined);
  store.current ??= makeStore();

  if (!fontsLoaded) return null;
  return (
    <Provider store={store.current}>
      <StatusBar style="light" />
      <Root />
    </Provider>
  );
}
