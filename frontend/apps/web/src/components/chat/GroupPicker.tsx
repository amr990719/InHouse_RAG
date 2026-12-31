"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "../ui";

/**
 * Sits in the message box and picks what a new chat searches: one folder or all of them. A chat
 * keeps its choice, so once it has messages the picker only shows it (`locked`).
 */
export function GroupPicker({
  groups,
  value,
  onChange,
  locked,
}: {
  groups: { id: string; name: string }[];
  value: string;
  onChange: (groupId: string) => void;
  locked?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const current = groups.find((g) => g.id === value);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const label = current?.name ?? "Choose a folder";
  if (locked || groups.length < 2) {
    return (
      <span
        title={locked ? "A chat keeps its folder. Start a new chat to change it." : undefined}
        className="flex h-9 max-w-56 items-center gap-2 rounded-lg bg-primary-fixed/45 px-2.5 text-sm font-medium text-primary"
      >
        <Icon name="folder_open" className="!text-[18px]" />
        <span className="truncate">{label}</span>
      </span>
    );
  }

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Search in: ${label}`}
        className="flex h-9 max-w-56 items-center gap-2 rounded-lg bg-primary-fixed/45 px-2.5 text-sm font-medium text-primary transition-colors hover:bg-primary-fixed/70"
      >
        <Icon name="folder_open" className="!text-[18px]" />
        <span className="truncate">{label}</span>
        <Icon name="expand_more" className="!text-lg" />
      </button>
      {open && (
        <div
          role="listbox"
          aria-label="Folders"
          className="absolute bottom-full left-0 z-50 mb-2 max-h-72 w-72 overflow-y-auto rounded-xl border border-outline-variant bg-surface-container-lowest py-1.5 shadow-card"
        >
          <p className="px-3 pt-1.5 pb-1 text-[13px] text-on-surface-variant">Search in</p>
          {groups.map((g) => {
            const selected = g.id === value;
            return (
              <button
                key={g.id}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => {
                  setOpen(false);
                  if (!selected) onChange(g.id);
                }}
                className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-surface-container ${
                  selected ? "font-semibold text-primary" : "text-on-surface"
                }`}
              >
                <Icon
                  name={selected ? "check" : "folder"}
                  className={`!text-lg ${selected ? "text-primary" : "text-on-surface-variant"}`}
                />
                <span className="truncate">{g.name}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
