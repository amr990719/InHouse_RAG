"use client";

import { useState } from "react";
import { errorMessage, useCreateRequestMutation } from "@inhouse/api-client";
import { Button, Notice } from "../ui";

/** "Request a quote": sends the chosen users and document packs to us. Nothing is charged online. */
export function RequestForm({
  orgId,
  seats,
  docPacks,
  label = "Request a quote",
}: {
  orgId: string;
  seats: number;
  docPacks: number;
  label?: string;
}) {
  const [create, { isLoading }] = useCreateRequestMutation();
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  return (
    <form
      method="post"
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const message = String(new FormData(form).get("message") ?? "").trim();
        setError(null);
        setSent(false);
        void create({
          orgId,
          requestIn: { seats, doc_packs: docPacks, message: message || null },
        }).then((r) => {
          if (r.error) setError(errorMessage(r.error));
          else {
            setSent(true);
            form.reset();
          }
        });
      }}
    >
      <label htmlFor="request-message" className="block text-sm font-bold">
        Message (optional)
      </label>
      <textarea
        id="request-message"
        name="message"
        rows={3}
        maxLength={1000}
        className="block w-full border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm"
      />
      {error && <Notice tone="error">{error}</Notice>}
      {sent && (
        <Notice tone="success">
          Request sent. We will contact you to agree on users and documents.
        </Notice>
      )}
      <Button type="submit" icon="request_quote" loading={isLoading}>
        {label}
      </Button>
    </form>
  );
}
