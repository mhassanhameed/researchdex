import { BadgeCheck, FileText } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { EvidenceThread } from "@/motion/EvidenceThread";
import { Reveal } from "@/motion/Reveal";
import { useWide } from "@/motion/useWide";

/**
 * The committed sample paper (public/samples/hidden-layer-width.pdf, a generated test paper),
 * with three sentences ResearchDex wrote about it and the quotes it verified on its pages. The
 * page text and quotes are the paper's own words, copied from the PDF.
 */
const PAGES: Record<number, string[]> = {
  1: [
    "We use the digits dataset distributed with scikit-learn, which has 1797 images of 8 by 8 pixels. We hold out 20 percent of the images for testing and standardise each feature using the training set statistics.",
    "The model is a perceptron with one hidden layer of either 32 or 64 units and rectified linear activations, trained on the cross-entropy loss. We optimise with Adam using a batch size of 64 for 40 epochs, with an L2 penalty of 0.0001. Each configuration is repeated with 3 random seeds. The step size was chosen by hand beforehand.",
  ],
  2: [
    "Table 1: Final test accuracy (percent), mean and standard deviation over seeds.",
    "The network with 64 units reaches a test accuracy of 84.91 percent, and the network with 32 units reaches 66.94 percent.",
    "A wider hidden layer gives a small improvement on this dataset.",
  ],
};

const CLAIMS: { text: string; page: number; quote: string }[] = [
  {
    text: "The 64-unit network reached 84.91 percent test accuracy and the 32-unit network reached 66.94 percent.",
    page: 2,
    quote:
      "the network with 64 units reaches a test accuracy of 84.91 percent, and the network with 32 units reaches 66.94 percent.",
  },
  {
    text: "They held out 20 percent of images for testing and standardised features using training set statistics.",
    page: 1,
    quote:
      "we hold out 20 percent of the images for testing and standardise each feature using the training set statistics.",
  },
  {
    text: "Each configuration was repeated with 3 random seeds.",
    page: 1,
    quote: "each configuration is repeated with 3 random seeds.",
  },
];

/** A paragraph with the quote (matched without regard to case) marked. */
function Marked({
  text,
  quote,
  markRef,
}: {
  text: string;
  quote: string | null;
  markRef: React.RefObject<HTMLElement | null>;
}): ReactNode {
  const at = quote ? text.toLowerCase().indexOf(quote.toLowerCase()) : -1;
  if (!quote || at < 0) return text;
  return (
    <>
      {text.slice(0, at)}
      <mark
        ref={markRef}
        className="rounded-[3px] bg-[rgb(250_204_21/0.38)] px-0.5 text-inherit shadow-[0_0_0_1px_rgb(180_83_9/0.35)]"
      >
        {text.slice(at, at + quote.length)}
      </mark>
      {text.slice(at + quote.length)}
    </>
  );
}

export function SamplePreview() {
  const [chosen, setChosen] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const from = useRef<HTMLElement | null>(null);
  const mark = useRef<HTMLElement | null>(null);
  const wide = useWide();
  const claim = CLAIMS[Math.min(chosen, CLAIMS.length - 1)] as (typeof CLAIMS)[number];

  return (
    <section className="mx-auto grid max-w-6xl gap-10 px-4 py-20 sm:px-6 lg:py-28">
      <Reveal className="grid max-w-2xl gap-4">
        <p className="readout">Evidence threads</p>
        <h2 className="font-display text-4xl leading-[1] tracking-display text-ink sm:text-5xl">
          Every sentence, back to its page.
        </h2>
        <p className="text-md leading-relaxed text-muted">
          Choose a sentence ResearchDex wrote about the sample paper to see the quote it checked on
          the page.
        </p>
      </Reveal>
      <Reveal>
        <div
          ref={box}
          className="relative grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:gap-24"
          data-testid="sample-preview"
        >
          <ul className="grid content-start gap-3" aria-label="Sentences about the sample paper">
            {CLAIMS.map((c, i) => (
              <li key={c.text}>
                <button
                  ref={(el) => {
                    // The thread starts at the chosen sentence.
                    if (i === chosen) from.current = el;
                  }}
                  type="button"
                  aria-pressed={i === chosen}
                  onClick={() => setChosen(i)}
                  className={cn(
                    "grid w-full gap-2 rounded-xl border bg-surface p-4 text-left text-md leading-relaxed text-ink-soft shadow-xs transition-[border-color,box-shadow,color]",
                    i === chosen
                      ? "border-a-300 text-ink shadow-[var(--shadow-glow)]"
                      : "border-line hover:border-a-200 hover:text-ink",
                  )}
                >
                  <span>{c.text}</span>
                  <span className="inline-flex items-center gap-1.5 text-sm font-medium text-success">
                    <BadgeCheck aria-hidden className="size-4" />
                    Quote found on page {c.page}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          <p className="sr-only" aria-live="polite">
            Quote found on page {claim.page}: {claim.quote}
          </p>
          <figure className="m-0 grid content-start gap-3">
            <div className="rounded-xl border border-line-strong bg-page p-6 text-[#1f2328] shadow-lg sm:p-8">
              <div className="mb-4 flex items-center justify-between gap-3 border-b border-[#e5e7eb] pb-3">
                <span className="font-serif text-[15px] font-semibold">
                  Hidden Layer Width and Digit Classification
                </span>
                <span className="shrink-0 font-mono text-xs text-page-muted">
                  page {claim.page}
                </span>
              </div>
              <div className="grid gap-3 font-serif text-[15px] leading-relaxed">
                {(PAGES[claim.page] ?? []).map((p) => (
                  <p key={p} className="m-0">
                    <Marked
                      text={p}
                      quote={
                        p.toLowerCase().includes(claim.quote.toLowerCase()) ? claim.quote : null
                      }
                      markRef={mark}
                    />
                  </p>
                ))}
              </div>
            </div>
            <figcaption className="flex items-center gap-2 text-sm text-muted">
              <FileText aria-hidden className="size-4 shrink-0" />
              Sample paper, generated for testing (not a real publication). Its text is shown as it
              appears in the PDF.
            </figcaption>
          </figure>

          {wide ? (
            <EvidenceThread container={box} from={from} to={mark} redrawKey={chosen} />
          ) : null}
        </div>
      </Reveal>
    </section>
  );
}
