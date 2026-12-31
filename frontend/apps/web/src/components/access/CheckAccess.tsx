"use client";

import { useState } from "react";
import {
  useCheckAccessQuery,
  useListDepartmentsQuery,
  useListMembersQuery,
  type ReasonOut,
} from "@inhouse/api-client";
import { Section, Skeleton } from "../settings/bits";
import { Icon, Notice, SelectField } from "../ui";

/** Answers "what can this person read, and why?" with the same rules the chat uses. */
export function CheckAccess({ orgId }: { orgId: string }) {
  const { data: members = [] } = useListMembersQuery({ orgId });
  const { data: departments = [] } = useListDepartmentsQuery({ orgId });
  const [userId, setUserId] = useState("");
  const { data, isFetching, isError } = useCheckAccessQuery({ orgId, userId }, { skip: !userId });
  const names = new Map(departments.map((d) => [d.id, d.name]));

  function why(r: ReasonOut): string {
    switch (r.kind) {
      case "admin":
        return "is an admin";
      case "company":
        return "open to the whole company";
      case "department":
        return `through ${names.get(r.department_id ?? "") ?? "a department"}`;
      case "person":
        return "given to this person";
      default:
        return "no access given";
    }
  }

  return (
    <Section title="Check access">
      <p className="text-sm text-on-surface-variant">
        See what a person can read and why. The chat follows exactly the same rules.
      </p>
      <div className="max-w-md">
        <SelectField
          id="check-person"
          label="Person"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          options={[
            { value: "", label: "Choose a person" },
            ...members.map((m) => ({ value: m.user_id, label: m.email })),
          ]}
        />
      </div>
      {isError && <Notice tone="error">Could not check this person.</Notice>}
      {userId && !data && isFetching && <Skeleton className="h-24 w-full" />}
      {userId && data && (
        <div className={isFetching ? "opacity-50" : ""}>
          {!data.can_chat && (
            <p className="mb-2 text-sm">
              Admins set up folders and documents. They do not use the chat.
            </p>
          )}
          <ul className="divide-y divide-outline-variant border border-outline-variant bg-surface-container-lowest">
            {data.folders.map((f) => {
              const open = f.level !== "none";
              return (
                <li key={f.group_id} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
                  <Icon
                    name={open ? "check_circle" : "block"}
                    className={`!text-lg ${open ? "text-success" : "text-outline"}`}
                  />
                  <span className={`min-w-0 flex-1 truncate ${open ? "font-bold" : ""}`}>
                    {f.name}
                  </span>
                  <span className="text-sm text-on-surface-variant">
                    {open ? (f.level === "write" ? "Can change" : "Can read") : "Cannot see it"}:{" "}
                    {f.reasons.map(why).join(", ")}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Section>
  );
}
