/**
 * Dev-only component gallery (flagship redesign): every primitive in the light theme and, beside
 * it, in the dark theme (`.theme-dark`). Not in production builds. /_dev/components
 */
import { ArrowRight, FileText, Plus, Trash2 } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { ClassPill, OutcomePill, ProvenancePill, StatusPill } from "@/components/pills";
import { EmptyChartArt, LostThreadArt, PaperThreadArt } from "@/components/illustrations";
import { Logo } from "@/components/Logo";
import { Aurora, StatTile, TickRuler } from "@/components/ui/atmosphere";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { CodeViewer } from "@/components/ui/code-viewer";
import { DataTable } from "@/components/ui/data-table";
import { Dialog } from "@/components/ui/dialog";
import { Disclosure, TechnicalDetails } from "@/components/ui/disclosure";
import { EmptyState } from "@/components/ui/empty-state";
import { Field } from "@/components/ui/field";
import { Menu, MenuItem } from "@/components/ui/menu";
import { LoadingBlock } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";
import { Stepper } from "@/components/ui/stepper";
import { Tab, TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { toast, Toaster } from "@/components/ui/toast";
import { Tooltip, TooltipProvider } from "@/components/ui/tooltip";
import { Counter } from "@/motion/Counter";
import { EvidenceThread } from "@/motion/EvidenceThread";

function Row({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-3">
      <h2 className="readout">{title}</h2>
      <div className="flex flex-wrap items-start gap-3">{children}</div>
    </section>
  );
}

function ThreadDemo() {
  const box = useRef<HTMLDivElement>(null);
  const a = useRef<HTMLSpanElement>(null);
  const b = useRef<HTMLQuoteElement>(null);
  const [key, setKey] = useState(0);
  return (
    <div ref={box} className="relative grid w-full gap-10 sm:grid-cols-2">
      <p className="text-sm">
        <button type="button" className="text-left" onClick={() => setKey(key + 1)}>
          <span ref={a} className="rounded bg-a-50 px-1 text-ink">
            The 64-unit network reached 84.91 percent test accuracy.
          </span>
        </button>
      </p>
      <blockquote
        ref={b}
        className="m-0 rounded-md border border-line bg-page p-3 font-mono text-xs text-[#1f2328]"
      >
        “the network with 64 units reaches a test accuracy of 84.91 percent”
      </blockquote>
      <EvidenceThread container={box} from={a} to={b} redrawKey={key} />
    </div>
  );
}

function Panel({ dark }: { dark: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className={`${dark ? "theme-dark" : ""} grain grid min-w-0 gap-8 bg-paper p-6 text-ink sm:p-8`}
    >
      <div className="relative overflow-hidden rounded-xl border border-line bg-surface p-6">
        <Aurora />
        <div className="relative grid gap-3">
          <TickRuler />
          <Logo />
          <h1 className="font-display text-5xl leading-[0.95]">
            Run the paper again. <span className="text-signal">See what holds.</span>
          </h1>
          <div className="flex flex-wrap gap-2">
            <Button variant="signal" size="lg">
              Start a study
              <ArrowRight aria-hidden />
            </Button>
            <Button variant="secondary" size="lg">
              Log in
            </Button>
          </div>
        </div>
      </div>

      <Row title="Buttons">
        <Button>
          <Plus aria-hidden />
          Primary
        </Button>
        <Button variant="signal">Signal</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="danger">
          <Trash2 aria-hidden />
          Danger
        </Button>
        <Button variant="link">Link</Button>
        <Button loading>Loading</Button>
        <Button disabled>Disabled</Button>
      </Row>

      <Row title="Inputs">
        <div className="grid w-full max-w-sm gap-3">
          <Field label="Study name" placeholder="Hidden layer width" hint="Shown on your list." />
          <Field label="Email" defaultValue="not-an-email" error="Enter a valid address." />
        </div>
      </Row>

      <Row title="Pills and badges">
        <StatusPill status="EXECUTING" />
        <StatusPill status="AWAITING_INPUT" />
        <StatusPill status="CLASSIFIED" />
        <StatusPill status="FAILED" />
        <ClassPill value="STRONG" />
        <ClassPill value="APPROXIMATE" />
        <ClassPill value="PARTIAL" />
        <ClassPill value="FAILED" />
        <ClassPill value="INCONCLUSIVE" />
        <OutcomePill outcome="equivalent_strict" />
        <OutcomePill outcome="not_equivalent" />
        <OutcomePill outcome="equivalent_approximate" fitted />
        <ProvenancePill label="STATED" />
        <ProvenancePill label="ASSUMED" />
        <ProvenancePill label="INFERRED" />
        <Badge tone="accent">Accent</Badge>
      </Row>

      <Row title="Status dots">
        {(["running", "waiting", "done", "failed", "idle"] as const).map((t) => (
          <span key={t} className="inline-flex items-center gap-2 text-sm">
            <StatusDot tone={t} />
            {t}
          </span>
        ))}
      </Row>

      <Row title="Readout tiles (counters)">
        <Card className="grid w-full grid-cols-2 gap-6 bg-graticule p-5 sm:grid-cols-4">
          <StatTile value={<Counter value={16} />} label="quotes checked" />
          <StatTile value={<Counter value={11} />} label="settings tracked" />
          <StatTile value={<Counter value={10} />} label="runs, none failed" />
          <StatTile value="5" label="results compared" />
        </Card>
      </Row>

      <Row title="Cards">
        <Card spotlight className="w-full max-w-sm">
          <CardHeader title="Spotlight card" description="Hover with a mouse." />
          <CardBody>
            <p className="text-sm text-muted">A soft glow follows the pointer.</p>
          </CardBody>
        </Card>
        <Card className="glow w-full max-w-sm p-4">
          <p className="text-sm">Active card (glow)</p>
        </Card>
        <Card className="corners w-full max-w-sm rounded-xl p-4">
          <p className="text-sm">Hero panel (instrument corners)</p>
        </Card>
      </Row>

      <Row title="Tabs">
        <Tabs defaultValue="overview" className="w-full">
          <TabList aria-label="Demo tabs" className="border-b border-line">
            {["overview", "paper", "code", "results"].map((t) => (
              <Tab key={t} value={t}>
                {t}
              </Tab>
            ))}
          </TabList>
          {["overview", "paper", "code", "results"].map((t) => (
            <TabPanel key={t} value={t} className="pt-3 text-sm text-muted">
              Panel: {t}
            </TabPanel>
          ))}
        </Tabs>
      </Row>

      <Row title="Callouts">
        <div className="grid w-full gap-2">
          <Callout tone="info" title="Info">
            Something to know.
          </Callout>
          <Callout tone="success" title="Done">
            It worked.
          </Callout>
          <Callout tone="warning" title="Our assumption">
            The paper does not say.
          </Callout>
          <Callout tone="danger" title="This study stopped">
            Something went wrong.
          </Callout>
        </div>
      </Row>

      <Row title="Overlays">
        <Menu label="More" trigger={<span className="px-3 text-sm">Menu ▾</span>} align="start">
          <MenuItem onSelect={() => undefined}>
            <FileText aria-hidden />
            Open
          </MenuItem>
          <MenuItem tone="danger" onSelect={() => undefined}>
            <Trash2 aria-hidden />
            Delete
          </MenuItem>
        </Menu>
        <Tooltip content="A short hint.">
          <Button variant="secondary">Tooltip</Button>
        </Tooltip>
        <Button variant="secondary" onClick={() => setOpen(true)}>
          Dialog
        </Button>
        <Button variant="secondary" onClick={() => toast("Study deleted", "success")}>
          Toast
        </Button>
        <Dialog
          open={open}
          onOpenChange={setOpen}
          title="Delete this study?"
          description="Its runs and results go; cost records stay."
          footer={
            <>
              <Button variant="secondary" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="danger">Delete</Button>
            </>
          }
        />
      </Row>

      <Row title="Disclosures">
        <div className="grid w-full gap-1">
          <Disclosure summary="What the paper leaves out" meta="6">
            Settings the paper does not give.
          </Disclosure>
          <TechnicalDetails>policy 1.2 · welch_t_one_sided · p = 0.9997</TechnicalDetails>
        </div>
      </Row>

      <Row title="Table">
        <div className="w-full">
          <DataTable
            rows={[
              { id: "1", name: "Learning rate", value: "0.001", label: "ASSUMED" },
              { id: "2", name: "Hidden units", value: "32, 64", label: "STATED" },
            ]}
            rowKey={(r) => r.id}
            columns={[
              { key: "n", header: "Setting", cell: (r) => r.name },
              { key: "v", header: "Value", cell: (r) => <code>{r.value}</code> },
              { key: "l", header: "Where from", cell: (r) => <ProvenancePill label={r.label} /> },
            ]}
          />
        </div>
      </Row>

      <Row title="Evidence thread (click the claim to redraw)">
        <ThreadDemo />
      </Row>

      <Row title="Stepper">
        <Stepper
          label="Demo"
          steps={[
            { key: "a", label: "Read the paper", state: "done" },
            { key: "b", label: "Check the results", state: "waiting", detail: "Your turn" },
            { key: "c", label: "Approve the run", state: "upcoming" },
          ]}
        />
      </Row>

      <Row title="Loading and empty">
        <div className="grid w-full gap-4 sm:grid-cols-2">
          <LoadingBlock label="Loading" lines={4} />
          <EmptyState art={<PaperThreadArt />} title="No studies yet">
            Upload a paper to start.
          </EmptyState>
          <EmptyState art={<EmptyChartArt />} title="Nothing measured yet" />
          <div className="grid place-items-center">
            <LostThreadArt />
          </div>
        </div>
      </Row>

      <Row title="Code viewer">
        <div className="w-full">
          <CodeViewer
            name="experiment.py"
            code={
              "import numpy as np\n\n# seeded, sandboxed\ndef run(seed: int) -> float:\n    rng = np.random.default_rng(seed)\n    return float(rng.normal())\n"
            }
          />
        </div>
      </Row>
    </div>
  );
}

export default function Components() {
  return (
    <TooltipProvider>
      <div className="grid min-h-dvh lg:grid-cols-2">
        <Panel dark={false} />
        <Panel dark />
      </div>
      <Toaster />
    </TooltipProvider>
  );
}
