import * as Full from "@radix-ui/react-dialog";
import { Maximize2, X } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import { studyPdfUrl, type Evidence } from "@/api/client";
import { drawRatio, drawWidth, highlightStyle } from "./geometry";

// The legacy build (here and in vite.config's alias): the default one needs browser features
// from late 2024 and shows nothing on a phone that is a year or two behind.
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/legacy/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

// Module level: react-pdf reloads the whole document if this object changes.
const PDF_OPTIONS = {
  standardFontDataUrl: "/pdfjs/standard_fonts/",
  cMapUrl: "/pdfjs/cmaps/",
  cMapPacked: true,
};

interface PageSize {
  width: number;
  height: number;
}

/**
 * The page drawn to fit its container, with the evidence marked. The paper stays black on
 * white in both themes. Text and annotation layers stay off: no HTML from the paper.
 */
function Sheet({
  evidence,
  minWidth,
  reveal,
}: {
  evidence: Evidence;
  /** Draw at least this wide (the full-page view), scrolling sideways if the screen is narrower. */
  minWidth?: number;
  /** Scroll the first mark into view once it is placed. */
  reveal: boolean;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const firstMark = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number>();
  const widthNow = useRef<number>(undefined);
  const [size, setSize] = useState<PageSize>();
  const [drawn, setDrawn] = useState(false);
  const [shown, setShown] = useState(false);

  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    const measure = () => {
      const next = drawWidth(widthNow.current, element.clientWidth);
      if (next === widthNow.current) return;
      widthNow.current = next;
      setDrawn(false);
      setWidth(next);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);

  const located = size !== undefined;
  // Once, when the page is first placed: closing the full-page view must not scroll the page
  // under the reader again.
  const revealed = useRef(false);
  useLayoutEffect(() => {
    if (!located || !reveal || revealed.current) return;
    revealed.current = true;
    firstMark.current?.scrollIntoView({ block: "center" });
  }, [located, reveal]);

  return (
    <div ref={frame} className="w-full min-w-0" style={{ minWidth }}>
      <div
        className="relative w-full overflow-hidden rounded-sm border border-line-strong bg-page shadow-xs [&_canvas]:!h-auto [&_canvas]:!w-full"
        data-testid="pdf-page"
        data-drawn={drawn}
        style={
          size ? { aspectRatio: `${size.width} / ${size.height}` } : { aspectRatio: "1 / 1.3" }
        }
      >
        {width ? (
          <Page
            pageNumber={evidence.page}
            width={width}
            devicePixelRatio={drawRatio(
              window.devicePixelRatio,
              width,
              size ? size.height / size.width : undefined,
            )}
            renderTextLayer={false}
            renderAnnotationLayer={false}
            loading={null}
            onLoadSuccess={(page) =>
              setSize(
                (current) => current ?? { width: page.originalWidth, height: page.originalHeight },
              )
            }
            onRenderSuccess={() => {
              setDrawn(true);
              setShown(true);
            }}
            key={width}
          />
        ) : null}
        {size
          ? evidence.rects.map((rect, index) => (
              <div
                key={rect.join(",")}
                ref={index === 0 ? firstMark : undefined}
                data-testid="evidence-highlight"
                aria-hidden
                className="pointer-events-none absolute border-b-2 border-highlight-line bg-highlight"
                style={highlightStyle(rect, size.width, size.height)}
              />
            ))
          : null}
        {/* Only until the page first appears: a redraw at a new width keeps the old picture. */}
        {drawn || shown ? null : (
          <p className="absolute inset-x-0 top-6 text-center text-sm text-page-muted" role="status">
            Drawing page {evidence.page}…
          </p>
        )}
      </div>
    </div>
  );
}

/** One PDF page with its evidence highlighted, and a full-screen view to read it closely. */
export default function PdfPage({
  studyId,
  evidence,
  reveal = true,
}: {
  studyId: string;
  evidence: Evidence;
  /** Scroll the quote into view when the page appears (off beside a list, where it would jump). */
  reveal?: boolean;
}) {
  const [full, setFull] = useState(false);
  return (
    <Document
      file={studyPdfUrl(studyId)}
      options={PDF_OPTIONS}
      className="grid min-w-0 gap-2"
      loading={<p className="p-4 text-sm text-muted">Loading the PDF…</p>}
      error={
        <p className="p-4 text-sm text-danger" role="alert">
          The page couldn&apos;t be drawn in this browser. The quote above is the paper&apos;s exact
          words, found on page {evidence.page}.
        </p>
      }
    >
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted">
          Page {evidence.page}. Pinch to zoom, or open it full size.
        </p>
        <button
          type="button"
          onClick={() => setFull(true)}
          className="inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-md px-2 text-sm font-medium text-accent transition-colors hover:bg-accent-soft active:bg-accent-soft sm:min-h-8"
          data-testid="open-full-page"
        >
          <Maximize2 aria-hidden className="size-4" />
          Open full page
        </button>
      </div>
      <Sheet key={evidence.id} evidence={evidence} reveal={reveal && !full} />
      <Full.Root open={full} onOpenChange={setFull}>
        <Full.Portal>
          <Full.Content
            data-testid="full-page"
            className="fixed inset-0 z-50 grid grid-rows-[auto_minmax(0,1fr)] bg-paper focus:outline-none"
          >
            <div className="flex h-14 items-center justify-between gap-3 border-b border-line bg-surface px-4">
              <Full.Title className="text-md font-semibold">Page {evidence.page}</Full.Title>
              <Full.Description className="sr-only">
                The paper&apos;s page at full size, with the quote highlighted.
              </Full.Description>
              <Full.Close
                className="grid size-11 place-items-center rounded-md text-muted hover:bg-n-100 hover:text-ink active:bg-n-150"
                aria-label="Close the full page"
              >
                <X aria-hidden className="size-5" />
              </Full.Close>
            </div>
            {/* Scrolls both ways: on a phone the page is wider than the screen, so it is readable. */}
            <div className="overflow-auto overscroll-contain p-3 sm:p-6">
              <div className="mx-auto max-w-5xl">
                <Sheet key={evidence.id} evidence={evidence} minWidth={880} reveal />
              </div>
            </div>
          </Full.Content>
        </Full.Portal>
      </Full.Root>
    </Document>
  );
}
