import { useLayoutEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import { studyPdfUrl, type Evidence } from "@/api/client";
import { highlightStyle } from "./geometry";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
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

/** One PDF page with its evidence highlighted. Text and annotation layers stay off: no paper HTML. */
export default function PdfPage({ studyId, evidence }: { studyId: string; evidence: Evidence }) {
  const frame = useRef<HTMLDivElement>(null);
  const firstMark = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number>();
  const [size, setSize] = useState<PageSize>();

  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    // Rounded and only ever updated on a real change: drawing the page can toggle a scrollbar,
    // and reacting to that would redraw the page for ever.
    const measure = () => {
      const next = Math.floor(element.clientWidth / 8) * 8;
      setWidth((current) => (current === next ? current : next));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);

  const located = size !== undefined;
  useLayoutEffect(() => {
    if (located) firstMark.current?.scrollIntoView({ block: "center" });
  }, [located, evidence.id]);

  return (
    <div ref={frame} className="w-full min-w-0">
      <Document
        file={studyPdfUrl(studyId)}
        options={PDF_OPTIONS}
        loading={<p className="p-4 text-sm text-muted">Loading the PDF…</p>}
        error={<p className="p-4 text-sm text-danger">The PDF could not be displayed.</p>}
      >
        <div className="relative w-full border border-line">
          <Page
            pageNumber={evidence.page}
            width={width}
            renderTextLayer={false}
            renderAnnotationLayer={false}
            onLoadSuccess={(page) =>
              setSize(
                (current) => current ?? { width: page.originalWidth, height: page.originalHeight },
              )
            }
          />
          {size
            ? evidence.rects.map((rect, index) => (
                <div
                  key={rect.join(",")}
                  ref={index === 0 ? firstMark : undefined}
                  data-testid="evidence-highlight"
                  aria-hidden
                  className="pointer-events-none absolute border-b-2 border-accent bg-accent/25"
                  style={highlightStyle(rect, size.width, size.height)}
                />
              ))
            : null}
        </div>
      </Document>
    </div>
  );
}
