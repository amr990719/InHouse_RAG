import Link from "next/link";
import type { Metadata } from "next";
import { Icon } from "@/components/ui";

export const metadata: Metadata = {
  title: "inhouse | Private RAG that runs in-house",
  description:
    "Chat with your company's documents. The language model, embeddings and vector search run in-house, so your text is not sent to a cloud AI provider.",
};

/** The path a document takes, shown in the hero. Every stage runs inside the boundary. */
const FLOW = [
  { icon: "description", label: "Your documents", note: "PDF, text, Markdown" },
  {
    icon: "data_array",
    label: "Local embedding model",
    note: "Text becomes vectors on our machine",
  },
  {
    icon: "database",
    label: "Your own vector collection",
    note: "One per company, or your Qdrant",
  },
  { icon: "memory", label: "Open-source language model", note: "Runs offline, no API key" },
  { icon: "task_alt", label: "Answer with sources", note: "Cites file and page" },
];

const CLOUD_RISKS = [
  "Your files are copied to a vendor's servers.",
  "Every question and every excerpt goes to a third-party model.",
  "The vendor's retention terms apply, not yours.",
  "You can't show an auditor where the text was processed.",
];

const INHOUSE_WINS = [
  "Embeddings are made by a local model. Document text does not go to an AI provider.",
  "Answers come from an open-source model on a network with no internet access.",
  "Each company's vectors sit in their own collection, or in your own Qdrant server.",
  "Outside models are opt-in. An admin has to add them and confirm consent.",
];

/** Mirrors workflows/chat.py: guardrail, retrieve, generate, guardrail. */
const STEPS = [
  {
    icon: "policy",
    title: "Check the question",
    text: "An input guardrail checks length and looks for prompt injection before anything else runs.",
  },
  {
    icon: "data_array",
    title: "Embed it locally",
    text: "The question is turned into a vector by the same local model that indexed your files.",
  },
  {
    icon: "travel_explore",
    title: "Search only your folder",
    text: "Vector search is filtered by company and folder, and hits from other folders are dropped again.",
  },
  {
    icon: "memory",
    title: "Answer in-house",
    text: "The built-in open-source model writes the answer from your excerpts. No key, no outside call.",
  },
  {
    icon: "fact_check",
    title: "Check and cite",
    text: "An output guardrail runs, and the answer shows exactly which file and page it came from.",
  },
];

const FEATURES = [
  {
    icon: "wifi_off",
    title: "Models without internet",
    text: "Model servers and the vector store run on an internal network with no internet and no open ports.",
  },
  {
    icon: "lan",
    title: "Separate data per company",
    text: "Each company gets its own vector collection, so one missing filter still can't cross companies.",
  },
  {
    icon: "dns",
    title: "Bring your own vector store",
    text: "Point inhouse at your own Qdrant server and keep your vectors on hardware you control.",
  },
  {
    icon: "key",
    title: "Keys encrypted at rest",
    text: "If you add an outside model, its API key is encrypted, never shown again and never logged.",
  },
  {
    icon: "visibility_off",
    title: "Private chats",
    text: "Admins manage the workspace, but they can't read the members' chats.",
  },
  {
    icon: "shield_lock",
    title: "Guardrails on every message",
    text: "Checks run before and after every model call, whichever model answers.",
  },
];

export default function Landing() {
  return (
    <div className="mx-auto max-w-6xl space-y-[clamp(3rem,7vw,6rem)]">
      {/* Hero */}
      <section className="relative overflow-hidden bg-primary text-on-primary">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.07] [background-image:radial-gradient(currentColor_1px,transparent_1px)] [background-size:20px_20px]"
        />
        <div className="relative grid gap-10 p-[clamp(1.5rem,4vw,3.5rem)] lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center">
          <div className="space-y-6">
            <p className="inline-flex items-center gap-2 border border-on-primary/25 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-on-primary-container">
              <Icon name="shield_lock" className="!text-sm" />
              Private RAG, built in-house
            </p>
            <h1 className="font-headline text-[clamp(2.1rem,1.3rem+3.2vw,3.75rem)] font-extrabold leading-[1.05] tracking-tight">
              Bring AI to your documents.{" "}
              <span className="text-on-primary-container">Not your documents to AI.</span>
            </h1>
            <p className="max-w-xl text-lg text-on-primary/80">
              inhouse runs the language model, the embeddings and the vector search itself, on
              servers whose models have no internet access. Your team chats with company documents
              and gets answers with sources. You don't hand your text to a cloud AI app.
            </p>
            <div className="flex flex-wrap gap-3">
              <Link
                href="/pricing"
                className="inline-flex items-center gap-2 bg-on-primary px-5 py-3 text-sm font-bold text-primary hover:bg-primary-fixed"
              >
                See pricing
                <Icon name="arrow_forward" className="!text-lg" />
              </Link>
              <Link
                href="#how"
                className="inline-flex items-center gap-2 border border-on-primary/40 px-5 py-3 text-sm font-bold text-on-primary hover:bg-on-primary/10"
              >
                How it works
              </Link>
            </div>
          </div>

          {/* Boundary diagram */}
          <div className="relative">
            <div className="border-2 border-dashed border-on-primary-container/70 bg-primary-container/60 p-5 sm:p-6">
              <p className="mb-4 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-on-primary-container">
                <Icon name="home_work" className="!text-base" />
                Inside your boundary
              </p>
              <ol>
                {FLOW.map((f, i) => (
                  <li key={f.label}>
                    <div className="flex items-center gap-3 bg-primary/70 p-3">
                      <span className="flex size-10 shrink-0 items-center justify-center bg-on-primary/10 text-on-primary-container">
                        <Icon name={f.icon} className="!text-xl" />
                      </span>
                      <span className="min-w-0">
                        <span className="block text-sm font-semibold">{f.label}</span>
                        <span className="block text-xs text-on-primary/70">{f.note}</span>
                      </span>
                    </div>
                    {i < FLOW.length - 1 && (
                      <span
                        aria-hidden
                        className="ml-8 block h-3 w-px bg-on-primary-container/60"
                      />
                    )}
                  </li>
                ))}
              </ol>
            </div>
            <div className="mt-4 flex items-center gap-3 border border-on-primary/20 px-4 py-3 text-sm text-on-primary/80">
              <Icon name="cloud_off" className="!text-2xl text-on-primary-container" />
              <span>
                <span className="font-semibold text-on-primary">
                  Not by default: a cloud AI provider.
                </span>{" "}
                Outside models are used only if an admin adds them.
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Cloud vs in-house */}
      <section aria-labelledby="why" className="space-y-8">
        <div className="max-w-2xl space-y-3">
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
            Why in-house
          </p>
          <h2
            id="why"
            className="font-headline text-[clamp(1.6rem,1.2rem+1.5vw,2.5rem)] font-extrabold text-primary"
          >
            Cloud AI apps are convenient. For internal documents, they're a risk.
          </h2>
          <p className="text-on-surface-variant">
            Contracts, HR files, designs and financials are exactly what a RAG system needs to read,
            and exactly what you shouldn't paste into someone else's service.
          </p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="border border-outline-variant bg-surface-container-lowest p-6 sm:p-8">
            <h3 className="mb-5 flex items-center gap-3 font-headline text-lg font-bold text-on-surface">
              <span className="flex size-10 items-center justify-center bg-surface-container-high text-on-surface-variant">
                <Icon name="cloud_upload" className="!text-xl" />
              </span>
              A typical cloud AI app
            </h3>
            <ul className="space-y-3">
              {CLOUD_RISKS.map((t) => (
                <li key={t} className="flex gap-3 text-sm text-on-surface-variant">
                  <Icon name="close" className="mt-0.5 !text-lg text-error" />
                  <span>{t}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="border-2 border-primary bg-surface-container-lowest p-6 shadow-card sm:p-8">
            <h3 className="mb-5 flex items-center gap-3 font-headline text-lg font-bold text-primary">
              <span className="flex size-10 items-center justify-center bg-primary text-on-primary">
                <Icon name="shield_lock" className="!text-xl" />
              </span>
              inhouse
            </h3>
            <ul className="space-y-3">
              {INHOUSE_WINS.map((t) => (
                <li key={t} className="flex gap-3 text-sm text-on-surface">
                  <Icon name="check" className="mt-0.5 !text-lg text-success" />
                  <span>{t}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* How a question is answered */}
      <section id="how" aria-labelledby="how-title" className="scroll-mt-8 space-y-8">
        <div className="max-w-2xl space-y-3">
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
            How it works
          </p>
          <h2
            id="how-title"
            className="font-headline text-[clamp(1.6rem,1.2rem+1.5vw,2.5rem)] font-extrabold text-primary"
          >
            Every step of a question, and where it runs
          </h2>
          <p className="text-on-surface-variant">
            Retrieval-augmented generation (RAG) means the model answers only from excerpts of your
            files. With inhouse, every one of these steps runs in-house.
          </p>
        </div>
        <ol className="grid gap-px border border-outline-variant bg-outline-variant sm:grid-cols-2 lg:grid-cols-5">
          {STEPS.map((s, i) => (
            <li key={s.title} className="flex flex-col gap-3 bg-surface-container-lowest p-5">
              <div className="flex items-center justify-between">
                <span className="font-headline text-3xl font-extrabold text-outline">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <Icon name={s.icon} className="!text-2xl text-primary" />
              </div>
              <h3 className="font-headline text-base font-bold text-primary">{s.title}</h3>
              <p className="text-sm text-on-surface-variant">{s.text}</p>
              <span className="mt-auto inline-flex w-fit items-center gap-1 bg-success-container px-2.5 py-0.5 text-xs font-bold text-on-success-container">
                <Icon name="home_work" className="!text-sm" />
                In-house
              </span>
            </li>
          ))}
        </ol>
      </section>

      {/* Security features */}
      <section aria-labelledby="security" className="space-y-8">
        <div className="max-w-2xl space-y-3">
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-secondary">
            Security by design
          </p>
          <h2
            id="security"
            className="font-headline text-[clamp(1.6rem,1.2rem+1.5vw,2.5rem)] font-extrabold text-primary"
          >
            Built so your knowledge base stays yours
          </h2>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div
              key={f.title}
              className="group border border-outline-variant bg-surface-container-lowest p-6 transition-shadow hover:shadow-card-hover"
            >
              <span className="mb-4 flex size-12 items-center justify-center bg-primary-fixed text-primary transition-colors group-hover:bg-primary group-hover:text-on-primary">
                <Icon name={f.icon} className="!text-2xl" />
              </span>
              <h3 className="mb-1 font-headline text-lg font-bold text-primary">{f.title}</h3>
              <p className="text-sm text-on-surface-variant">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Closing call to action */}
      <section className="flex flex-col items-start gap-6 border-2 border-primary bg-primary-fixed p-[clamp(1.5rem,4vw,3rem)] md:flex-row md:items-center md:justify-between">
        <div className="max-w-2xl space-y-2">
          <h2 className="font-headline text-[clamp(1.5rem,1.1rem+1.4vw,2.25rem)] font-extrabold text-primary">
            Give your team answers, and keep your documents out of other people's clouds.
          </h2>
          <p className="text-on-primary-fixed/80">
            We set up inhouse for your company. Choose users and document packs, and we activate
            your workspace.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Link
            href="/pricing"
            className="inline-flex items-center gap-2 bg-primary px-5 py-3 text-sm font-bold text-on-primary hover:bg-primary-container"
          >
            See pricing
            <Icon name="arrow_forward" className="!text-lg" />
          </Link>
          <Link
            href="/sign-in"
            className="bg-surface-container-lowest px-5 py-3 text-sm font-bold text-primary hover:bg-surface"
          >
            Sign in
          </Link>
        </div>
      </section>
    </div>
  );
}
