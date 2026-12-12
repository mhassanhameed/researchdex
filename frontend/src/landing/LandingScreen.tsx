import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import {
  ArrowRight,
  BadgeCheck,
  BookOpenCheck,
  Boxes,
  FileSearch,
  FlaskConical,
  Gauge,
  Lock,
  ScrollText,
  ShieldCheck,
  Tags,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ThemeButton } from "@/components/PublicShell";
import { Logo } from "@/components/Logo";
import { ProvenancePill } from "@/components/pills";
import { Aurora, TickRuler } from "@/components/ui/atmosphere";
import { Button } from "@/components/ui/button";
import { TooltipProvider } from "@/components/ui/tooltip";
import { evaluationQuery, tally } from "@/evaluation/data";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { Counter } from "@/motion/Counter";
import { Reveal } from "@/motion/Reveal";
import { useReducedMotion } from "@/motion/useReducedMotion";
import { cn } from "@/lib/cn";
import { PipelineArt } from "./PipelineArt";
import { SamplePreview } from "./SamplePreview";

function Header() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  return (
    <header
      className={cn(
        "sticky top-0 z-30 border-b transition-[background-color,border-color] duration-300",
        scrolled ? "glass border-line" : "border-transparent",
      )}
    >
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-4 sm:px-6">
        <Link to="/" className="mr-4 inline-flex min-h-11 items-center" aria-label="ResearchDex">
          <Logo />
        </Link>
        <nav aria-label="Main" className="hidden items-center gap-1 text-sm md:flex">
          <a href="#how" className="rounded-md px-2.5 py-2 text-muted hover:text-ink">
            How it works
          </a>
          <a href="#trust" className="rounded-md px-2.5 py-2 text-muted hover:text-ink">
            Why you can trust it
          </a>
          <Link to="/evaluation" className="rounded-md px-2.5 py-2 text-muted hover:text-ink">
            Evaluation
          </Link>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <ThemeButton />
          <Button variant="secondary" size="sm" asChild>
            <Link to="/login">Log in</Link>
          </Button>
        </div>
      </div>
    </header>
  );
}

/** Gentle parallax on the hero art (desktop, no reduced motion): a CSS variable from scroll. */
function useParallax() {
  const ref = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    const el = ref.current;
    if (!el || reduced) return;
    let frame = 0;
    const on = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() =>
        el.style.setProperty("--parallax", `${Math.min(window.scrollY, 600) * -0.08}px`),
      );
    };
    window.addEventListener("scroll", on, { passive: true });
    return () => {
      window.removeEventListener("scroll", on);
      cancelAnimationFrame(frame);
      el.style.removeProperty("--parallax");
    };
  }, [reduced]);
  return ref;
}

function Hero() {
  const art = useParallax();
  return (
    <section className="relative overflow-hidden border-b border-line">
      <Aurora />
      <div className="absolute inset-0 bg-graticule [mask-image:linear-gradient(to_bottom,black,transparent_85%)]" />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-4 pt-14 pb-20 sm:px-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.95fr)] lg:pt-20 lg:pb-28">
        <div className="grid content-start gap-7">
          <TickRuler className="max-w-md" />
          <h1 className="font-display text-[clamp(3rem,6.6vw,5.75rem)] leading-[0.92] font-[740] tracking-display text-balance text-ink">
            Run the paper again. <span className="text-signal">See what holds.</span>
          </h1>
          <p className="max-w-[34rem] text-lg leading-relaxed text-ink-soft sm:text-xl sm:leading-relaxed">
            ResearchDex reads a computational paper, ties every detail to its page, runs the
            experiment in a sandbox and tells you plainly how close the results came.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="signal" size="lg" asChild>
              <Link to="/login">
                Log in to start a study
                <ArrowRight aria-hidden />
              </Link>
            </Button>
            <Button variant="secondary" size="lg" asChild>
              <Link to="/register">Have an invite? Create your account</Link>
            </Button>
          </div>
          <p className="readout">
            For computational papers: machine learning, optimisation, simulation
          </p>
        </div>
        <div
          ref={art}
          className="relative mx-auto w-full max-w-[520px] [transform:translate3d(0,var(--parallax,0),0)]"
        >
          <div className="corners rounded-xl border border-line bg-surface/70 p-3 shadow-lg backdrop-blur-sm dark:shadow-[var(--shadow-lg),0_0_80px_-30px_var(--color-glow)]">
            <PipelineArt className="h-auto w-full" />
          </div>
        </div>
      </div>
    </section>
  );
}

const STEPS: { icon: LucideIcon; title: string; body: ReactNode }[] = [
  {
    icon: FileSearch,
    title: "Upload a paper",
    body: "A PDF, or an arXiv link. It is opened and read inside a sandbox with no network.",
  },
  {
    icon: ScrollText,
    title: "Every detail is tied to its page",
    body: "Settings, results and claims are pulled out with the sentence they came from. Code checks each quote against the PDF's own text before anything depends on it.",
  },
  {
    icon: Tags,
    title: "Every setting says where it came from",
    body: (
      <>
        <span className="block">
          Nothing is quietly guessed. Each value carries one label, and a label is never upgraded
          without evidence.
        </span>
        <span className="mt-3 flex flex-wrap gap-1.5">
          <ProvenancePill label="STATED" />
          <ProvenancePill label="DERIVED" />
          <ProvenancePill label="ASSUMED" />
          <ProvenancePill label="INFERRED" />
        </span>
      </>
    ),
  },
  {
    icon: Boxes,
    title: "A coding agent writes the experiment",
    body: "It writes the code, runs a quick check and tries to fix what fails, in a limited number of rounds; if it still fails, the study stops and says why. You see the plan and its estimated cost, and nothing large runs until you approve it.",
  },
  {
    icon: FlaskConical,
    title: "Seeded runs in a sandbox",
    body: "Several seeds per setting, no network and no secrets. Every run is recorded with its seed, duration and hardware.",
  },
  {
    icon: Gauge,
    title: "A plain verdict, then what's missing",
    body: "Equivalence tests compare our runs with the paper's numbers, and fixed rules, not a model, decide the result. Settings the paper leaves out can be estimated from its own results and checked on results held back.",
  },
];

/** "How it works": six steps; the thread on the left fills as you scroll past them. */
function HowItWorks() {
  const box = useRef<HTMLOListElement>(null);
  const fill = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    const el = box.current;
    const bar = fill.current;
    if (!el || !bar) return;
    if (reduced) {
      bar.style.transform = "scaleY(1)";
      return;
    }
    let frame = 0;
    const on = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const progress = (window.innerHeight * 0.6 - r.top) / r.height;
        bar.style.transform = `scaleY(${Math.max(0, Math.min(1, progress))})`;
      });
    };
    on();
    window.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => {
      window.removeEventListener("scroll", on);
      window.removeEventListener("resize", on);
      cancelAnimationFrame(frame);
    };
  }, [reduced]);
  return (
    <section id="how" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-20 sm:px-6 lg:py-28">
      <div className="grid gap-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
        <Reveal className="grid content-start gap-4 lg:sticky lg:top-28 lg:self-start">
          <p className="readout">How it works</p>
          <h2 className="font-display text-4xl leading-[1] tracking-display text-ink sm:text-5xl">
            From a PDF to an honest answer.
          </h2>
          <p className="max-w-md text-md leading-relaxed text-muted">
            Six steps, each one recorded. Models suggest; code checks every suggestion before
            anything depends on it.
          </p>
        </Reveal>
        <ol ref={box} className="relative grid gap-4">
          <div
            aria-hidden
            className="absolute top-6 bottom-6 left-[1.6875rem] w-px bg-line-strong"
          />
          <div
            ref={fill}
            aria-hidden
            className="absolute top-6 bottom-6 left-[1.6875rem] w-px origin-top bg-[linear-gradient(to_bottom,var(--color-accent),var(--color-accent-2),var(--color-accent-3))] shadow-[0_0_10px_var(--color-glow)]"
            style={{ transform: "scaleY(0)" }}
          />
          {STEPS.map((s, i) => (
            <Reveal as="li" key={s.title} delay={40} className="relative flex gap-5">
              <span className="relative z-10 grid size-14 shrink-0 place-items-center rounded-xl border border-line-strong bg-surface shadow-sm">
                <s.icon aria-hidden className="size-5 text-accent" />
              </span>
              <div className="grid flex-1 gap-1.5 rounded-xl border border-line bg-surface p-5 shadow-xs">
                <span className="readout">Step {i + 1}</span>
                <h3 className="text-lg font-semibold text-ink">{s.title}</h3>
                <div className="text-md leading-relaxed text-muted">{s.body}</div>
              </div>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}

const TRUST: { icon: LucideIcon; title: string; body: string; wide?: boolean; art?: ReactNode }[] =
  [
    {
      icon: BadgeCheck,
      title: "Models propose, code verifies",
      body: "Every model output is a typed proposal that code validates before anything uses it. A sentence whose quote can't be found on its page is marked “Not verified” instead of shown as fact.",
      wide: true,
      art: (
        <div className="grid gap-2 font-mono text-xs" aria-hidden>
          <div className="flex items-center gap-2 rounded-md border border-line bg-raised px-3 py-2">
            <span className="size-1.5 rounded-full bg-accent" />
            <span className="text-muted">proposal</span>
            <span className="ml-auto text-ink-soft">quote + page</span>
          </div>
          <div className="ml-6 flex items-center gap-2 rounded-md border border-success-line bg-success-bg px-3 py-2 text-success">
            <BadgeCheck className="size-3.5" />
            found on the page
          </div>
          <div className="ml-6 flex items-center gap-2 rounded-md border border-line bg-raised px-3 py-2 text-muted">
            <span className="size-3.5 rounded-full border border-dashed border-n-400" />
            not found: marked Not verified
          </div>
        </div>
      ),
    },
    {
      icon: BookOpenCheck,
      title: "Every claim links to its page",
      body: "Follow any setting or result back to the highlighted sentence in the PDF.",
    },
    {
      icon: Lock,
      title: "Code runs sealed off",
      body: "Generated code runs in a sandbox: no network, no secrets, never inside the app itself.",
    },
    {
      icon: ShieldCheck,
      title: "Labels never flatter",
      body: "A close match is called a close match. A scaled-down run never counts as a match for an absolute number, and a result used to estimate settings is marked as fitted.",
    },
    {
      icon: Gauge,
      title: "Our own scorecard, misses included",
      body: "We wrote down the checks and their targets before running them, and publish every result.",
    },
  ];

function Trust() {
  return (
    <section
      id="trust"
      className="relative scroll-mt-20 overflow-hidden border-y border-line bg-raised"
    >
      <div className="absolute inset-0 bg-graticule opacity-70" />
      <div className="relative mx-auto grid max-w-6xl gap-12 px-4 py-20 sm:px-6 lg:py-28">
        <Reveal className="grid max-w-2xl gap-4">
          <p className="readout">Why you can trust it</p>
          <h2 className="font-display text-4xl leading-[1] tracking-display text-ink sm:text-5xl">
            Built to be checked, not believed.
          </h2>
        </Reveal>
        <div className="grid gap-4 md:grid-cols-6">
          {TRUST.map((t, i) => (
            <Reveal
              key={t.title}
              delay={i * 60}
              className={cn(
                "spotlight grid content-start gap-3 rounded-xl border border-line bg-surface p-6 shadow-xs transition-colors hover:border-a-200",
                t.wide ? "md:col-span-4 md:grid-cols-2 md:gap-8" : "md:col-span-2",
              )}
            >
              <div className="grid content-start gap-3">
                <span className="grid size-10 place-items-center rounded-lg bg-accent-soft">
                  <t.icon aria-hidden className="size-5 text-accent" />
                </span>
                <h3 className="text-lg font-semibold text-ink">{t.title}</h3>
                <p className="text-md leading-relaxed text-muted">{t.body}</p>
              </div>
              {t.art ? <div className="self-center">{t.art}</div> : null}
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

/** Live from the committed evaluation file: counted in the browser, never typed in. */
function Scorecard() {
  const { data } = useQuery(evaluationQuery);
  const t = data ? tally(data) : null;
  return (
    <section className="mx-auto grid max-w-6xl gap-10 px-4 py-24 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-center lg:py-32">
      <Reveal className="grid content-start gap-4">
        <p className="readout">Evaluation</p>
        <h2 className="font-display text-4xl leading-[1] tracking-display text-ink sm:text-5xl">
          We publish our own scorecard.
        </h2>
        <p className="max-w-md text-md leading-relaxed text-muted">
          {t
            ? `${t.total} checks on test papers and real papers. Met means the measured rate hit its target. With samples this small, a met target is not always backed by its 95% interval; the evaluation page shows every interval.`
            : "Checks on test papers and real papers, each with its target."}
        </p>
        <Link
          to="/evaluation"
          className="group inline-flex min-h-11 w-fit items-center gap-2 font-medium text-accent"
        >
          See every check, target and caveat
          <ArrowRight
            aria-hidden
            className="size-4 transition-transform group-hover:translate-x-0.5"
          />
        </Link>
      </Reveal>
      <Reveal delay={80}>
        <div
          className="corners grid grid-cols-3 overflow-hidden rounded-xl border border-line bg-surface shadow-md"
          data-testid="landing-scorecard"
        >
          {(
            [
              ["Met", t?.met, "text-success"],
              ["Missed", t?.missed, "text-danger"],
              ["Not judged", t?.notJudged, "text-muted"],
            ] as const
          ).map(([name, n, colour], i) => (
            <div
              key={name}
              className={cn("grid gap-2 bg-graticule p-5 sm:p-7", i > 0 && "border-l border-line")}
            >
              <span className="readout">{name}</span>
              <span
                className={cn("font-display text-5xl leading-none font-[720] sm:text-6xl", colour)}
              >
                {n === undefined ? "–" : <Counter value={n} />}
              </span>
            </div>
          ))}
        </div>
      </Reveal>
    </section>
  );
}

function FinalCta() {
  return (
    <section className="relative overflow-hidden border-t border-line">
      <Aurora quiet />
      <Reveal className="relative mx-auto grid max-w-3xl justify-items-center gap-6 px-4 py-24 text-center sm:px-6 lg:py-32">
        <h2 className="font-display text-4xl leading-[1] tracking-display text-ink sm:text-6xl">
          Try it on a paper you know.
        </h2>
        <p className="max-w-lg text-lg leading-relaxed text-muted">
          Accounts are by invitation. Log in, or create your account with your invite code.
        </p>
        <div className="flex flex-wrap justify-center gap-3">
          <Button variant="signal" size="lg" asChild>
            <Link to="/login">
              Log in
              <ArrowRight aria-hidden />
            </Link>
          </Button>
          <Button variant="secondary" size="lg" asChild>
            <Link to="/register">Create your account</Link>
          </Button>
        </div>
      </Reveal>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 gap-y-4 px-4 py-10 sm:px-6">
        <Logo />
        <p className="max-w-sm text-sm text-muted">
          Evidence-linked reproduction studies for computational papers.
        </p>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 text-sm sm:ml-auto">
          <a href="#how" className="text-muted hover:text-ink">
            How it works
          </a>
          <Link to="/evaluation" className="text-muted hover:text-ink">
            Evaluation
          </Link>
          <Link to="/login" className="text-muted hover:text-ink">
            Log in
          </Link>
          <Link to="/register" className="text-muted hover:text-ink">
            Create your account
          </Link>
        </nav>
      </div>
    </footer>
  );
}

/** The public front page for visitors who are not logged in (also at /welcome). */
export function LandingScreen() {
  useDocumentTitle(null);
  return (
    <TooltipProvider>
      <div className="grain min-h-dvh bg-paper">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-md"
        >
          Skip to content
        </a>
        <Header />
        <main id="main">
          <Hero />
          <HowItWorks />
          <Trust />
          <SamplePreview />
          <Scorecard />
          <FinalCta />
        </main>
        <Footer />
      </div>
    </TooltipProvider>
  );
}
