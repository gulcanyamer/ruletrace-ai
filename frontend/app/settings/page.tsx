"use client";

import { useTheme } from "next-themes";
import { ErrorState, Loading, PageHeader, Panel, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";

export default function SettingsPage() {
  const system = useApi(api.system);
  const { theme, setTheme } = useTheme();
  const s = system.data;
  return (
    <>
      <PageHeader title="Settings" description="Model and privacy settings are read from the server environment (.env). They are shown here so you always know where your documents go." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Data and privacy">
          {system.loading && <Loading />}
          {system.error && <ErrorState message={system.error} />}
          {s && (
            <>
              <p className={s.sends_data_externally ? "rounded-md bg-review-soft p-3 text-sm text-review" : "rounded-md bg-ok-soft p-3 text-sm text-ok"}>{s.privacy_notice}</p>
              <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm text-ink-2">
                <li>Uploaded files and the database are stored in the server data directory, which is excluded from Git.</li>
                <li>Document text is treated as untrusted data. Passages with instruction-like text are flagged and left out of answers. This filter catches common patterns, not every possible attack.</li>
                <li>Answers are decision support, not legal advice or an official compliance decision.</li>
              </ul>
            </>
          )}
        </Panel>
        <Panel title="Models">
          {s && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
              <dt className="text-ink-3">Embeddings</dt><dd>{s.embedding_model} <span className="text-ink-3">({s.embedding_backend})</span></dd>
              <dt className="text-ink-3">Reranker</dt><dd>{s.reranker}</dd>
              <dt className="text-ink-3">Answer generation</dt><dd>{s.llm_provider === "extractive" ? "Extractive, no LLM" : `${s.llm_provider}: ${s.llm_model}`}</dd>
              <dt className="text-ink-3">Uploads</dt><dd>{s.read_only ? "Disabled in this demo" : <>{s.max_upload_mb} MB per file, {s.supported_formats.join(", ").toUpperCase()}</>}</dd>
              <dt className="text-ink-3">Version</dt><dd>{s.version}</dd>
            </dl>
          )}
          <p className="mt-4 text-sm text-ink-2">
            To use a local LLM, set <code className="rounded bg-surface-2 px-1">RULETRACE_LLM_PROVIDER=ollama</code> and <code className="rounded bg-surface-2 px-1">RULETRACE_LLM_MODEL</code>, then restart the API. For multilingual neural embeddings, install the <code className="rounded bg-surface-2 px-1">neural</code> extra and set <code className="rounded bg-surface-2 px-1">RULETRACE_EMBEDDING_BACKEND=sentence-transformers</code>.
          </p>
        </Panel>
        <Panel title="Appearance">
          <Segmented label="Theme" value={(theme ?? "system") as "system" | "light" | "dark"} onChange={setTheme} options={[{ value: "system", label: "System" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
        </Panel>
      </div>
    </>
  );
}
