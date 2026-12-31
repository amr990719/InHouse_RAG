"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { defaultModel, hostedModels, modelLabel, type AgentOut } from "@inhouse/api-client";
import { Icon } from "../ui";

/** Sits in the message box. The platform's hosted model is the default when there is one, else the
 * built-in local model; neither needs a user API key. */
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
  const box = useRef<HTMLDivElement>(null);
  const fallback = defaultModel(agents);
  const hosted = hostedModels(agents);
  const builtIns = agents.filter((a) => a.is_platform && a.kind === "local");
  const external = agents.filter((a) => !a.is_platform && !a.egress_blocked);
  const current = agents.find((a) => a.id === value && !a.egress_blocked) ?? fallback;

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function choose(id: string) {
    onChange(id);
    setOpen(false);
  }

  function Option({ agent }: { agent: AgentOut }) {
    const selected = agent.id === current?.id;
    return (
      <button
        role="option"
        aria-selected={selected}
        onClick={() => choose(agent.id)}
        className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-surface-container-low ${
          selected ? "bg-primary-fixed font-bold text-primary" : "text-on-surface"
        }`}
      >
        <Icon name={selected ? "check" : "radio_button_unchecked"} className="text-outline" />
        <span className="truncate">{modelLabel(agent)}</span>
        {agent.key_last4 && (
          <span className="ml-auto font-mono text-xs text-outline">•••• {agent.key_last4}</span>
        )}
      </button>
    );
  }

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen(!open)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex h-9 max-w-64 items-center gap-1.5 rounded-lg px-2.5 text-sm text-on-surface-variant transition-colors hover:bg-surface-container disabled:opacity-50"
      >
        <span className="truncate">{current ? modelLabel(current) : "Choose a model"}</span>
        <Icon name="expand_more" className="!text-lg" />
      </button>
      {open && (
        <div
          role="listbox"
          className="absolute bottom-full left-0 z-50 mb-2 w-80 overflow-hidden rounded-xl border border-outline-variant bg-surface-container-lowest shadow-card"
        >
          <p className="px-3 pt-3 pb-1 text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
            Built-in · free, runs locally
          </p>
          {builtIns.map((a) => (
            <Option key={a.id} agent={a} />
          ))}
          {hosted.length > 0 && (
            <>
              <p className="px-3 pt-3 pb-1 text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
                Platform · paid in credits
              </p>
              {hosted.map((a) => (
                <Option key={a.id} agent={a} />
              ))}
            </>
          )}
          {external.length > 0 && (
            <>
              <p className="px-3 pt-3 pb-1 text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
                Your external models
              </p>
              {external.map((a) => (
                <Option key={a.id} agent={a} />
              ))}
            </>
          )}
          <Link
            href="/agents"
            className="mt-2 flex w-full items-center gap-2 border-t border-outline-variant px-3 py-3 text-left text-sm font-bold text-primary hover:bg-surface-container-low"
          >
            <Icon name="settings" /> Manage models in Agents
          </Link>
        </div>
      )}
    </div>
  );
}
