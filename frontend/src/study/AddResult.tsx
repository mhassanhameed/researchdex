import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, understandingQuery, type NewTarget, type Target } from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Disclosure } from "@/components/ui/disclosure";
import { Field, inputClass } from "@/components/ui/field";
import { cn } from "@/lib/cn";

const EMPTY = { description: "", metric: "", value: "", quote: "", page: "" };

/** A result the paper reports that the reading missed. The server checks the quote on its page
 *  and the value inside the quote; a refusal says why. */
export function AddResult({
  studyId,
  onAdded,
}: {
  studyId: string;
  onAdded: (target: Target) => void;
}) {
  const client = useQueryClient();
  const [form, setForm] = useState(EMPTY);
  const add = useMutation({
    mutationFn: (target: NewTarget) => api.addTarget(studyId, target),
    onSuccess: async (target) => {
      onAdded(target);
      setForm(EMPTY);
      await client.invalidateQueries({ queryKey: understandingQuery(studyId).queryKey });
    },
  });
  const field = (name: keyof typeof EMPTY) => ({
    value: form[name],
    required: true,
    onChange: (event: { target: { value: string } }) => {
      setForm({ ...form, [name]: event.target.value });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate({
      description: form.description.trim(),
      metric: form.metric.trim(),
      split: "test",
      value: form.value.trim(),
      uncertainty: "",
      page: Number(form.page),
      quote: form.quote.trim(),
      primary: true,
    });
  };
  return (
    <Disclosure summary="Add a result" testId="add-result">
      <form onSubmit={submit} className="grid gap-4 rounded-lg border border-line p-4">
        <p className="text-muted">
          Is a result missing? Add it with the words the paper uses. We check that the quote is on
          that page and contains the value. If the paper prints a ±, include it in the quote.
        </p>
        <Field
          label="Description"
          hint="What was measured, e.g. ResNet-20 test error on CIFAR-10"
          minLength={3}
          maxLength={300}
          {...field("description")}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="grid content-start gap-1.5">
            <label htmlFor="add-result-kind" className="text-sm font-medium text-ink">
              Kind
            </label>
            <select id="add-result-kind" className={inputClass} defaultValue="scalar">
              <option value="scalar">One number, on the test set</option>
            </select>
          </div>
          <Field label="Metric" hint="e.g. error (%)" maxLength={100} {...field("metric")} />
          <Field label="Value" hint="As printed, e.g. 8.75" maxLength={40} {...field("value")} />
          <Field
            label="Page"
            hint="Page number in the PDF"
            type="number"
            min={1}
            max={2000}
            {...field("page")}
          />
        </div>
        <div className="grid gap-1.5">
          <label htmlFor="add-result-quote" className="text-sm font-medium text-ink">
            Quote from the paper
          </label>
          <textarea
            id="add-result-quote"
            className={cn(inputClass, "py-2")}
            rows={2}
            minLength={8}
            maxLength={600}
            {...field("quote")}
          />
        </div>
        {add.error ? <ErrorNote message={add.error.message} /> : null}
        <Button type="submit" className="justify-self-start" loading={add.isPending}>
          Add this result
        </Button>
      </form>
    </Disclosure>
  );
}
