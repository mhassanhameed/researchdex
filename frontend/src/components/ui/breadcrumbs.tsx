import { Link } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";
import { Fragment } from "react";

export interface Crumb {
  label: string;
  /** The study the crumb opens; with `tab`, that tab of it. No study: the studies list. */
  studyId?: string;
  tab?: "overview" | "paper" | "code" | "results" | "missing" | "lab" | "activity";
  /** A study title or other text a person typed (left out of the plain-language check). */
  userText?: boolean;
}

const LINK =
  "inline-flex min-h-8 max-w-[16rem] items-center rounded-sm text-muted transition-colors hover:text-ink active:text-ink";

/**
 * Where this page sits: every level above it is a link, the page itself is plain text. On a
 * phone a long trail wraps between its parts, never inside a word.
 */
export function Breadcrumbs({ trail, here }: { trail: Crumb[]; here: string }) {
  return (
    <nav aria-label="Breadcrumb" data-testid="breadcrumbs">
      <ol className="flex flex-wrap items-center gap-x-1 text-xs font-medium">
        {trail.map((crumb) => (
          <Fragment key={`${crumb.studyId ?? ""}|${crumb.tab ?? ""}|${crumb.label}`}>
            <li className="min-w-0">
              {crumb.studyId ? (
                <Link
                  to="/studies/$studyId"
                  params={{ studyId: crumb.studyId }}
                  search={crumb.tab ? { tab: crumb.tab } : {}}
                  className={LINK}
                >
                  <span className="truncate" data-user-text={crumb.userText || undefined}>
                    {crumb.label}
                  </span>
                </Link>
              ) : (
                <Link to="/" className={LINK}>
                  {crumb.label}
                </Link>
              )}
            </li>
            <li aria-hidden className="text-faint">
              <ChevronRight className="size-3.5" />
            </li>
          </Fragment>
        ))}
        <li aria-current="page" className="min-w-0 truncate text-ink-soft">
          {here}
        </li>
      </ol>
    </nav>
  );
}
