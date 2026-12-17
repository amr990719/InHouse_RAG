import type { AgentOut } from "./generated";

/** The external providers offered in the apps. The backend supports more; these are the ones shown. */
export interface ExternalProvider {
  id: "anthropic" | "openai" | "google" | "xai";
  name: string;
  company: string;
  /** Suggested model names. Users can type any name their key can use. */
  models: string[];
  keyUrl: string;
}

export const EXTERNAL_PROVIDERS: ExternalProvider[] = [
  {
    id: "anthropic",
    name: "Claude",
    company: "Anthropic",
    models: ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"],
    keyUrl: "https://console.anthropic.com/settings/keys",
  },
  {
    id: "openai",
    name: "ChatGPT",
    company: "OpenAI",
    models: ["gpt-4o", "gpt-4o-mini"],
    keyUrl: "https://platform.openai.com/api-keys",
  },
  {
    id: "google",
    name: "Gemini",
    company: "Google",
    models: ["gemini-2.5-flash", "gemini-2.5-pro"],
    keyUrl: "https://aistudio.google.com/apikey",
  },
  {
    id: "xai",
    name: "Grok",
    company: "xAI",
    models: ["grok-4"],
    keyUrl: "https://console.x.ai",
  },
];

/** The built-in, locally hosted open-source model: the default, no API key needed. */
export function builtInModel(agents: AgentOut[] | undefined): AgentOut | undefined {
  return agents?.find((a) => a.is_platform && a.kind === "local");
}

/** "Claude · claude-sonnet-5-5", or "Built-in · llama3.1:8b". */
export function modelLabel(agent: AgentOut): string {
  if (agent.is_platform && agent.kind === "local") return `Built-in · ${agent.model}`;
  const provider = EXTERNAL_PROVIDERS.find((p) => p.id === agent.provider);
  return `${provider?.name ?? agent.provider} · ${agent.model}`;
}
