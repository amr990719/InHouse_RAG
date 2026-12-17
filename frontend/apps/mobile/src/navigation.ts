export type RootStackParamList = {
  SignIn: undefined;
  SignUp: undefined;
  Main: undefined;
  AddAgent: undefined;
  Group: { groupId: string; name: string };
  /** chatId null = a new chat, created when the first message is sent. */
  ChatRoom: { chatId: string | null; groupId: string; title: string };
};

export type TabParamList = {
  Library: undefined;
  Chat: undefined;
  Agents: undefined;
};
