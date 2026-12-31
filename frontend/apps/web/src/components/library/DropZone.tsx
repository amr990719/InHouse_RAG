"use client";

import { useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { Icon } from "../ui";

/** A drop target that also opens the file picker on click or Enter. */
export function DropZone({
  onFiles,
  onBrowse,
  disabled,
}: {
  onFiles: (files: File[]) => void;
  onBrowse: () => void;
  disabled?: boolean;
}) {
  const [over, setOver] = useState(false);
  // dragenter/dragleave also fire for child elements, so count them to avoid flicker.
  const depth = useRef(0);

  function onDrop(e: DragEvent) {
    e.preventDefault();
    depth.current = 0;
    setOver(false);
    if (!disabled) onFiles(Array.from(e.dataTransfer.files));
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onBrowse();
    }
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label="Drop files here or press Enter to choose files"
      aria-disabled={disabled}
      onClick={() => !disabled && onBrowse()}
      onKeyDown={onKey}
      onDragEnter={(e) => {
        e.preventDefault();
        depth.current += 1;
        setOver(true);
      }}
      onDragOver={(e) => e.preventDefault()}
      onDragLeave={() => {
        depth.current -= 1;
        if (depth.current <= 0) setOver(false);
      }}
      onDrop={onDrop}
      className={`group flex cursor-pointer flex-col items-center gap-1 border-2 border-dashed px-6 py-8 text-center transition-colors outline-none focus-visible:border-primary focus-visible:bg-primary-fixed ${
        over
          ? "border-primary bg-primary-fixed"
          : "border-outline-variant bg-surface-container-lowest hover:border-outline hover:bg-surface"
      } ${disabled ? "cursor-not-allowed opacity-50" : ""}`}
    >
      <span
        className={`mb-2 flex size-12 items-center justify-center transition-colors ${
          over ? "bg-primary text-on-primary" : "bg-primary-fixed text-primary"
        }`}
      >
        <Icon
          name={disabled ? "progress_activity" : "upload_file"}
          className={`!text-2xl ${disabled ? "animate-spin" : "transition-transform group-hover:-translate-y-0.5"}`}
        />
      </span>
      <p className="font-bold text-primary">
        {disabled ? "Uploading…" : over ? "Drop to upload" : "Drag files here, or click to choose"}
      </p>
      <p className="text-sm text-on-surface-variant">
        PDF, Word, CSV, .txt and .md files up to 20 MB.
      </p>
    </div>
  );
}
