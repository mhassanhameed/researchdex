import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import {
  BookOpenCheck,
  FileUp,
  FlaskConical,
  ListChecks,
  Scale,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { useId, useRef, useState, type DragEvent, type FormEvent } from "react";
import { api, ApiError, fieldError, formError, studiesQuery, type Study } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Breadcrumbs } from "@/components/ui/breadcrumbs";
import { PageHeader } from "@/components/ui/page-header";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { DEMO, REFUSAL } from "@/demo/demo";
import { cn } from "@/lib/cn";

function useStudyCreated() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return async (study: Study) => {
    await client.invalidateQueries({ queryKey: studiesQuery.queryKey });
    await navigate({ to: "/studies/$studyId", params: { studyId: study.id } });
  };
}

/** Upload is parsed by hand, so its refusals are about the file and carry no field details. */
const FILE_REFUSED = new Set([400, 413, 415]);

const kb = (bytes: number) =>
  bytes > 1_000_000
    ? `${(bytes / 1_000_000).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1000))} KB`;

function UploadForm() {
  const fileInput = useId();
  const fileErrorId = `${fileInput}-error`;
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const onSuccess = useStudyCreated();
  const upload = useMutation({
    mutationFn: (pdf: File) => {
      setProgress(0);
      return api.uploadStudyWithProgress(pdf, title, setProgress);
    },
    onSuccess,
    onSettled: () => setProgress(null),
  });

  const fileProblem =
    upload.error instanceof ApiError && FILE_REFUSED.has(upload.error.status)
      ? upload.error.message
      : null;
  const uploadProblem = fileProblem ? null : formError(upload.error, ["title"]);

  function choose(next: File | null) {
    setFile(next);
    if (upload.isError) upload.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (file) upload.mutate(file);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files[0];
    if (dropped) choose(dropped);
  }

  return (
    <form onSubmit={submit} className="grid gap-4" aria-label="Upload a PDF">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
        className={cn(
          "relative grid justify-items-center gap-2 rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors",
          dragging ? "border-accent bg-a-50" : "border-line-strong bg-raised hover:border-n-300",
          fileProblem && "border-danger-line bg-danger-bg",
        )}
      >
        <span className="grid size-11 place-items-center rounded-full bg-surface text-accent shadow-xs">
          <UploadCloud aria-hidden className="size-5" />
        </span>
        {file ? (
          <p className="text-sm">
            <span className="font-medium text-ink">{file.name}</span>{" "}
            <span className="text-muted">· {kb(file.size)}</span>
          </p>
        ) : (
          <p className="text-sm text-ink-soft">
            <span className="font-medium text-ink">Drop a PDF here</span> or choose one
          </p>
        )}
        <label htmlFor={fileInput} className="sr-only">
          PDF file
        </label>
        <input
          ref={input}
          id={fileInput}
          type="file"
          accept="application/pdf,.pdf"
          required
          aria-describedby={fileProblem ? fileErrorId : undefined}
          aria-invalid={fileProblem ? true : undefined}
          onChange={(e) => choose(e.target.files?.[0] ?? null)}
          className="text-sm text-muted file:mr-3 file:min-h-9 file:cursor-pointer file:rounded-md file:border file:border-line-strong file:bg-surface file:px-3 file:text-sm file:font-medium file:text-ink hover:file:bg-n-50"
        />
        <p className="text-xs text-muted">Computational papers work best. Up to 50 MB.</p>
      </div>
      {fileProblem ? <ErrorNote id={fileErrorId} message={fileProblem} /> : null}
      <Field
        label="Title (optional)"
        placeholder="Defaults to the file name"
        value={title}
        error={fieldError(upload.error, "title")}
        onChange={(e) => {
          setTitle(e.target.value);
          if (upload.isError) upload.reset();
        }}
      />
      {progress !== null ? (
        <div className="grid gap-1.5" role="status" aria-live="polite">
          <div className="h-1.5 overflow-hidden rounded-full bg-n-100">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-200"
              style={{ width: `${Math.round(progress * 100)}%` }}
            />
          </div>
          <p className="text-xs text-muted">
            {progress < 1
              ? `Uploading… ${Math.round(progress * 100)}%`
              : "Uploaded. Opening your study…"}
          </p>
        </div>
      ) : null}
      {uploadProblem ? <ErrorNote message={uploadProblem} /> : null}
      <Button type="submit" size="lg" disabled={DEMO || !file} loading={upload.isPending}>
        <FileUp aria-hidden />
        {upload.isPending ? "Uploading…" : "Upload PDF"}
      </Button>
    </form>
  );
}

function ArxivForm() {
  const [arxivId, setArxivId] = useState("");
  const onSuccess = useStudyCreated();
  const importing = useMutation({
    mutationFn: () => api.importArxiv(arxivId.trim(), ""),
    onSuccess,
  });

  const importProblem = formError(importing.error, ["arxiv_id"]);

  function submit(event: FormEvent) {
    event.preventDefault();
    importing.mutate();
  }

  return (
    <form onSubmit={submit} className="grid gap-3" aria-label="Import from arXiv">
      <Field
        label="arXiv ID"
        placeholder="1412.6980"
        hint="The identifier only, not a link."
        required
        value={arxivId}
        error={fieldError(importing.error, "arxiv_id")}
        onChange={(e) => {
          setArxivId(e.target.value);
          if (importing.isError) importing.reset();
        }}
      />
      {importProblem ? <ErrorNote message={importProblem} /> : null}
      <Button type="submit" variant="secondary" disabled={DEMO} loading={importing.isPending}>
        {importing.isPending ? "Importing…" : "Import from arXiv"}
      </Button>
    </form>
  );
}

/** Synthetic papers written for testing; byte-identical to the evaluation fixtures. */
export const SAMPLES = [
  {
    file: "/samples/hidden-layer-width.pdf",
    name: "hidden-layer-width.pdf",
    title: "Hidden Layer Width and Digit Classification",
    blurb: "A small neural network on handwritten digits: does a wider hidden layer help?",
    tag: "Machine learning",
  },
  {
    file: "/samples/closed-outbreak.pdf",
    name: "closed-outbreak.pdf",
    title: "A Compartmental Model of a Closed Outbreak",
    blurb: "An epidemic model (susceptible, infected, removed) and the curve it predicts.",
    tag: "Simulation",
  },
] as const;

function Samples() {
  const onSuccess = useStudyCreated();
  const [busy, setBusy] = useState<string | null>(null);
  const start = useMutation({
    mutationFn: async (sample: (typeof SAMPLES)[number]) => {
      setBusy(sample.file);
      const response = await fetch(sample.file);
      if (!response.ok) throw new Error("The sample paper couldn't be loaded.");
      const blob = await response.blob();
      return api.uploadStudy(
        new File([blob], sample.name, { type: "application/pdf" }),
        sample.title,
      );
    },
    onSuccess,
    onSettled: () => setBusy(null),
  });
  return (
    <div className="grid gap-3">
      <div className="grid gap-1">
        <h2 className="text-md font-semibold">Or try a sample paper</h2>
        <p className="text-sm text-muted">
          Short synthetic papers written for testing ResearchDex, not real publications.
        </p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2">
        {SAMPLES.map((sample) => (
          <li key={sample.file}>
            <Card className="grid h-full gap-3 p-4">
              <div className="grid gap-1">
                <p className="text-xs font-medium text-accent">{sample.tag}</p>
                <p className="font-medium text-ink">{sample.title}</p>
                <p className="text-sm text-muted">{sample.blurb}</p>
              </div>
              <Button
                variant="secondary"
                className="justify-self-start"
                disabled={DEMO || (start.isPending && busy !== sample.file)}
                loading={busy === sample.file}
                onClick={() => start.mutate(sample)}
              >
                Try this paper
              </Button>
            </Card>
          </li>
        ))}
      </ul>
      {start.error ? <ErrorNote message={start.error.message} /> : null}
    </div>
  );
}

const STEPS = [
  {
    icon: BookOpenCheck,
    title: "We read the paper",
    text: "Method, settings and reported results, each linked to a quote on its page.",
  },
  {
    icon: ListChecks,
    title: "You choose what to test",
    text: "Confirm the results to reproduce and approve the plan and its cost.",
  },
  {
    icon: FlaskConical,
    title: "We run the experiment",
    text: "A coding agent writes the code; it runs in an isolated sandbox.",
  },
  {
    icon: Scale,
    title: "You see an honest comparison",
    text: "Paper versus our runs, with what the paper leaves out spelled out.",
  },
];

export function NewStudyScreen() {
  useDocumentTitle("New study");
  return (
    <section className="grid gap-8">
      <Breadcrumbs trail={[{ label: "Studies" }]} here="New study" />
      <PageHeader
        title="Start a new study"
        description="Give us a computational paper. We'll find the results it reports, rebuild the experiment, and tell you plainly how close our runs come."
      />
      {DEMO ? <Callout tone="info">{REFUSAL}</Callout> : null}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <div className="grid gap-6">
          <Card className="w-full p-5">
            <UploadForm />
          </Card>
          <Samples />
        </div>
        <div className="grid gap-6">
          <Card className="w-full p-5">
            <h2 className="mb-4 flex items-center gap-2 text-md font-semibold">
              <Sparkles aria-hidden className="size-4 text-accent" />
              How it works
            </h2>
            <ol className="grid gap-4">
              {STEPS.map((step, i) => (
                <li key={step.title} className="flex gap-3">
                  <span className="grid size-8 shrink-0 place-items-center rounded-full bg-a-50 text-accent">
                    <step.icon aria-hidden className="size-4" />
                  </span>
                  <div className="grid gap-0.5">
                    <p className="text-sm font-medium text-ink">
                      {i + 1}. {step.title}
                    </p>
                    <p className="text-sm text-muted">{step.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Card>
          <Card className="w-full p-5">
            <h2 className="mb-3 text-md font-semibold">Import from arXiv</h2>
            <ArxivForm />
          </Card>
        </div>
      </div>
    </section>
  );
}
