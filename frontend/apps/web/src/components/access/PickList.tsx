"use client";

import { useState } from "react";
import { TextField } from "../ui";

/** Checkboxes with a filter once the list is long. */
export function PickList({
  id,
  label,
  options,
  selected,
  onChange,
  empty,
}: {
  id: string;
  label: string;
  options: { id: string; label: string }[];
  selected: string[];
  onChange: (ids: string[]) => void;
  empty: string;
}) {
  const [filter, setFilter] = useState("");
  const shown = options.filter((o) => o.label.toLowerCase().includes(filter.toLowerCase()));
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 font-bold">{label}</legend>
      {options.length > 8 && (
        <TextField
          id={`${id}-filter`}
          label="Filter"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      )}
      {options.length === 0 && <p className="text-on-surface-variant">{empty}</p>}
      {options.length > 0 && (
        <div className="max-h-48 divide-y divide-outline-variant overflow-y-auto border border-outline-variant">
          {shown.map((o) => (
            <label
              key={o.id}
              className="flex cursor-pointer items-center gap-2.5 px-3 py-2 hover:bg-surface"
            >
              <input
                type="checkbox"
                checked={selected.includes(o.id)}
                onChange={(e) =>
                  onChange(
                    e.target.checked ? [...selected, o.id] : selected.filter((x) => x !== o.id),
                  )
                }
              />
              <span className="min-w-0 truncate">{o.label}</span>
            </label>
          ))}
          {shown.length === 0 && <p className="px-3 py-2 text-on-surface-variant">No match.</p>}
        </div>
      )}
    </fieldset>
  );
}
