import { CircleAlert } from "lucide-react";

/** Something went wrong and the person should know: red, announced as an alert. */
export function ErrorNote({ message, id }: { message: string; id?: string }) {
  return (
    <p id={id} role="alert" className="flex items-start gap-2 text-sm text-danger">
      <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0">{message}</span>
    </p>
  );
}
