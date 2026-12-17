"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { builtInModel, modelLabel, type AgentOut } from "@inhouse/api-client";
import { Icon } from "../ui";

/** Sits in the message box. The built-in local model is the default and needs no API key. */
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
  const builtIn = builtInModel(agents);
  const builtIns = agents.filter((a) => a.is_platform && a.kind === "local");
  const external = agents.filter((a) => !a.is_platform && !a.egress_blocked);
  const current = agents.find((a) => a.id === value && !a.egress_blocked) ?? builtIn;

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
        className="flex max-w-64 items-center gap-1.5 border border-outline-variant bg-surface-container-lowest px-3 py-1.5 text-sm font-semibold text-on-surface-variant hover:border-primary disabled:opacity-50"
      >
        <Icon name="smart_toy" />
        <span className="truncate">{current ? modelLabel(current) : "Choose a model"}</span>
        <Icon name="expand_more" />
      </button>
      {open && (
        <div
          role="listbox"
          className="absolute bottom-full left-0 z-50 mb-2 w-80 border border-outline-variant bg-surface shadow-card"
        >
          <p className="px-3 pt-3 pb-1 text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
            Built-in · free, runs locally
          </p>
          {builtIns.map((a) => (
            <Option key={a.id} agent={a} />
          ))}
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
