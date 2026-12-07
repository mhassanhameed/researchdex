import { useEffect } from "react";

const SITE = "ResearchDex";

/** The browser tab's title for a page (and, on a study, for the tab being read). */
export function useDocumentTitle(...parts: (string | null | undefined)[]) {
  const title = [...parts.filter(Boolean), SITE].join(" · ");
  useEffect(() => {
    document.title = title;
    return () => {
      document.title = SITE;
    };
  }, [title]);
}
