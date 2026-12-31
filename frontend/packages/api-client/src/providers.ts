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

/** Models the platform hosts with a cloud provider (e.g. Amazon Bedrock): no user key, paid in credits. */
export function hostedModels(agents: AgentOut[] | undefined): AgentOut[] {
  return agents?.filter((a) => a.is_platform && a.kind === "managed" && !a.egress_blocked) ?? [];
}

/** A new chat starts on the platform's hosted model when there is one, else on the built-in one. */
export function defaultModel(agents: AgentOut[] | undefined): AgentOut | undefined {
  return hostedModels(agents)[0] ?? builtInModel(agents);
}

/** Display names of providers the platform runs itself (never a user's own key). */
const PLATFORM_PROVIDER_NAMES: Record<string, string> = { bedrock: "Amazon Bedrock" };

/** "Claude · claude-sonnet-5-5", "Built-in · llama3.1:8b", or "Amazon Bedrock · qwen.qwen3-32b-v1:0". */
export function modelLabel(agent: AgentOut): string {
  if (agent.is_platform && agent.kind === "local") return `Built-in · ${agent.model}`;
  const provider = EXTERNAL_PROVIDERS.find((p) => p.id === agent.provider);
  const name = provider?.name ?? PLATFORM_PROVIDER_NAMES[agent.provider] ?? agent.provider;
  return `${name} · ${agent.model}`;
}
