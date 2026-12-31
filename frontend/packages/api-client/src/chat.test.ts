import { describe, expect, it } from "vitest";
import type { MessageOut } from "./generated";
import { applyEvent, sourcePlace, toView, type ChatMessageView } from "./chat";

const start: ChatMessageView = { role: "assistant", text: "", sources: [], pending: true };

describe("applyEvent", () => {
  it("builds the answer from tokens and keeps it pending until done", () => {
    let m = applyEvent(start, { type: "token", text: "Hel" });
    m = applyEvent(m, { type: "token", text: "lo" });
    expect(m).toMatchObject({ text: "Hello", pending: true });
    m = applyEvent(m, { type: "sources", sources: [] });
    expect(applyEvent(m, { type: "done" })).toMatchObject({ text: "Hello", pending: false });
  });

  it("shows an error from the provider next to what was written", () => {
    const m = applyEvent(start, {
      type: "error",
      detail: "The API key is invalid.",
      code: "key_invalid",
    });
    expect(m.error).toBe("The API key is invalid.");
  });

  it("ignores title events (the page uses them for the chat list)", () => {
    expect(applyEvent(start, { type: "title", title: "x" })).toBe(start);
  });
});

describe("toView", () => {
  const stored: MessageOut = {
    id: "1",
    role: "assistant",
    content: "",
    sources: [],
    error: null,
    status: "generating",
    created_at: "2026-01-01T00:00:00Z",
  };

  it("marks an answer the server is still writing as pending, so the screen shows Thinking", () => {
    expect(toView(stored)).toMatchObject({ text: "", pending: true });
  });

  it("shows a finished answer as complete", () => {
    expect(toView({ ...stored, content: "Hi", status: "done" })).toMatchObject({
      text: "Hi",
      pending: false,
    });
  });
});

describe("sourcePlace", () => {
  const base = { index: 1, document_id: "d", filename: "report.md", snippet: "" };
  it("names the folder, the nearest headings and the pages", () => {
    const heading = "Report 2024 > Q3 > Expenses";
    expect(sourcePlace({ ...base, folder: "Finance", heading, page: 3, page_to: 4 })).toBe(
      "Finance · Q3 > Expenses · Pages 3 to 4",
    );
    expect(sourcePlace({ ...base, page: null })).toBe("");
  });
});
