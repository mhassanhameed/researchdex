import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useId, useState, type FormEvent } from "react";
import { api, ApiError, fieldError, formError, studiesQuery, type Study } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { DEMO, REFUSAL } from "@/demo/demo";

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

function UploadForm() {
  const fileInput = useId();
  const fileErrorId = `${fileInput}-error`;
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const onSuccess = useStudyCreated();
  const upload = useMutation({
    mutationFn: (pdf: File) => api.uploadStudy(pdf, title),
    onSuccess,
  });

  const fileProblem =
    upload.error instanceof ApiError && FILE_REFUSED.has(upload.error.status)
      ? upload.error.message
      : null;
  const uploadProblem = fileProblem ? null : formError(upload.error, ["title"]);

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
          aria-describedby={fileProblem ? fileErrorId : undefined}
          aria-invalid={fileProblem ? true : undefined}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            if (upload.isError) upload.reset();
          }}
          className="min-h-11 w-full rounded-md border border-line bg-surface p-2 text-sm"
        />
        {fileProblem ? <ErrorNote id={fileErrorId} message={fileProblem} /> : null}
      </div>
      <Field
        label="Title (optional)"
        value={title}
        error={fieldError(upload.error, "title")}
        onChange={(e) => {
          setTitle(e.target.value);
          if (upload.isError) upload.reset();
        }}
      />
      {uploadProblem ? <ErrorNote message={uploadProblem} /> : null}
      <Button type="submit" disabled={DEMO || upload.isPending || !file}>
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
    <form onSubmit={submit} className="grid gap-4" aria-label="Import from arXiv">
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
      <Button type="submit" variant="quiet" disabled={DEMO || importing.isPending}>
        {importing.isPending ? "Importing…" : "Import from arXiv"}
      </Button>
    </form>
  );
}

export function NewStudyScreen() {
  return (
    <section className="grid max-w-md gap-8">
      <h1 className="text-2xl font-semibold tracking-tight">New study</h1>
      {DEMO ? <p className="text-sm text-muted">{REFUSAL}</p> : null}
      <UploadForm />
      <div className="border-t border-line pt-8">
        <ArxivForm />
      </div>
    </section>
  );
}
