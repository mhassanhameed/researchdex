import { Link } from "@tanstack/react-router";
import { FileText } from "lucide-react";
import type { Evidence } from "@/api/client";

interface Props {
  studyId: string;
  ids: readonly string[];
  evidence: ReadonlyMap<string, Evidence>;
}

export function EvidenceLinks({ studyId, ids, evidence }: Props) {
  const found = ids.flatMap((id) => evidence.get(id) ?? []);
  if (found.length === 0) return <p className="text-sm text-muted">No verified evidence.</p>;
  return (
    <ul className="flex flex-wrap gap-x-4">
      {found.map((item) => (
        <li key={item.id}>
          <Link
            to="/studies/$studyId/evidence/$evidenceId"
            params={{ studyId, evidenceId: item.id }}
            aria-label={`Open evidence on page ${item.page}: ${item.text}`}
            className="inline-flex min-h-11 items-center gap-1.5 text-sm text-accent underline"
          >
            <FileText aria-hidden className="size-4" />
            Page {item.page}
          </Link>
        </li>
      ))}
    </ul>
  );
}
