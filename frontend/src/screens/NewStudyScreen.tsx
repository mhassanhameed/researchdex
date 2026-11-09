import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useId, useState, type FormEvent } from "react";
import { api, studiesQuery, type Study } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";

function useStudyCreated() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return async (study: Study) => {
    await client.invalidateQueries({ queryKey: studiesQuery.queryKey });
    await navigate({ to: "/studies/$studyId", params: { studyId: study.id } });
  };
}

function UploadForm() {
  const fileInput = useId();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const onSuccess = useStudyCreated();
  const upload = useMutation({
    mutationFn: (pdf: File) => api.uploadStudy(pdf, title),
    onSuccess,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (file) upload.mutate(file);
  }

  return (
    <form onSubmit={submit} className="grid gap-4" aria-label="Upload a PDF">
      <div className="grid gap-1.5">
        <label htmlFor={fileInput} className="text-sm font-medium">
          PDF file
        </label>
        <input
          id={fileInput}
          type="file"
          accept="application/pdf,.pdf"
          required
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="min-h-11 w-full rounded-md border border-line bg-surface p-2 text-sm"
        />
      </div>
      <Field label="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} />
      {upload.error ? <ErrorNote message={upload.error.message} /> : null}
      <Button type="submit" disabled={upload.isPending || !file}>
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

  function submit(event: FormEvent) {
    event.preventDefault();
    importing.mutate();
  }

  return (
    <form onSubmit={submit} className="grid gap-4" aria-label="Import from arXiv">
      <Field
        label="arXiv ID"
        placeholder="1412.6980"
        hint="The identifier only, not a link."
        required
        value={arxivId}
        onChange={(e) => setArxivId(e.target.value)}
      />
      {importing.error ? <ErrorNote message={importing.error.message} /> : null}
      <Button type="submit" variant="quiet" disabled={importing.isPending}>
        {importing.isPending ? "Importing…" : "Import from arXiv"}
      </Button>
    </form>
  );
}

export function NewStudyScreen() {
  return (
    <section className="grid max-w-md gap-8">
      <h1 className="text-2xl font-semibold tracking-tight">New study</h1>
      <UploadForm />
      <div className="border-t border-line pt-8">
        <ArxivForm />
      </div>
    </section>
  );
}
