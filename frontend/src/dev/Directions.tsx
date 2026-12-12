/**
 * Dev-only exploration (flagship redesign, step 1): the landing hero, a study Overview and one
 * Results card in three directions. Values come from the committed sample paper
 * ("Hidden layer width", public/samples) and its recorded study, labelled as such.
 * Open /_dev/directions?d=A|B|C&theme=light|dark.
 */
import "./directions.css";

const STAGES = [
  "Read PDF",
  "Extract",
  "Verify quotes",
  "Plan",
  "Write code",
  "Quick check",
  "Sandbox runs",
  "Compare",
  "Diagnose",
  "Estimate",
  "Revise",
];

function params() {
  const q = new URLSearchParams(window.location.search);
  const d = (q.get("d") ?? "A").toUpperCase();
  return { d: ["A", "B", "C"].includes(d) ? d : "A", dark: q.get("theme") === "dark" };
}

/** Interval chart shared by the three mocks: paper value, our mean and 90% interval, band. */
function Interval({
  stroke,
  band,
  paper,
  ink,
  muted,
  width = 520,
}: {
  stroke: string;
  band: string;
  paper: string;
  ink: string;
  muted: string;
  width?: number;
}) {
  const lo = 60;
  const hi = 100;
  const x = (v: number) => 24 + ((v - lo) / (hi - lo)) * (width - 48);
  return (
    <svg viewBox={`0 0 ${width} 110`} width="100%" role="img" aria-label="Interval chart">
      <rect x={x(83.41)} y={18} width={x(86.41) - x(83.41)} height={58} fill={band} rx={2} />
      {[60, 70, 80, 90, 100].map((t) => (
        <g key={t}>
          <line x1={x(t)} x2={x(t)} y1={80} y2={86} stroke={muted} />
          <text x={x(t)} y={102} fontSize={11} fill={muted} textAnchor="middle">
            {t}%
          </text>
        </g>
      ))}
      <line x1={24} x2={width - 24} y1={80} y2={80} stroke={muted} strokeOpacity={0.5} />
      <line
        x1={x(84.91)}
        x2={x(84.91)}
        y1={10}
        y2={80}
        stroke={paper}
        strokeWidth={2}
        strokeDasharray="4 3"
      />
      <text x={x(84.91) - 6} y={12} fontSize={11} fill={ink} textAnchor="end">
        Paper 84.91%
      </text>
      <line
        x1={x(84.2)}
        x2={x(89.3)}
        y1={50}
        y2={50}
        stroke={stroke}
        strokeWidth={3}
        strokeLinecap="round"
      />
      <circle cx={x(86.74)} cy={50} r={6} fill={stroke} />
      <text x={x(86.74) + 10} y={40} fontSize={11} fill={ink}>
        Our runs 86.74%
      </text>
    </svg>
  );
}

// ---------------------------------------------------------------- A: precision instrument

function PipelineA() {
  return (
    <div className="grid-bg" style={{ padding: "28px 20px", borderRadius: 6 }}>
      <svg viewBox="0 0 1100 120" width="100%" aria-hidden>
        <line x1="40" x2="1060" y1="40" y2="40" className="hairline" strokeWidth="1.5" />
        {STAGES.map((s, i) => {
          const cx = 40 + i * 102;
          const done = i < 8;
          const running = i === 8;
          return (
            <g key={s}>
              <circle
                cx={cx}
                cy={40}
                r={running ? 9 : 6}
                fill={done ? "var(--accent)" : "var(--panel)"}
                stroke="var(--accent)"
                strokeWidth="1.5"
                style={running ? { filter: "drop-shadow(0 0 8px var(--glow))" } : undefined}
              />
              <text
                x={cx}
                y={78}
                fontSize="11"
                textAnchor="middle"
                fill="var(--ink)"
                style={{ fontFamily: "Inter Variable" }}
              >
                {s}
              </text>
              <text
                x={cx}
                y={96}
                fontSize="9.5"
                textAnchor="middle"
                fill="var(--muted)"
                style={{ fontFamily: "Martian Mono Variable" }}
              >
                {
                  [
                    "2.1s",
                    "16 q",
                    "16/16",
                    "10 runs",
                    "1 round",
                    "passed",
                    "10/10",
                    "5",
                    "5 leads",
                    "…",
                    "",
                  ][i]
                }
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function DirectionA() {
  return (
    <>
      <section className="grid-bg" style={{ borderBottom: "1px solid var(--line)" }}>
        <div className="dx-wrap" style={{ paddingTop: 28 }}>
          <div className="ruler" />
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "minmax(0,1.1fr) minmax(0,1fr)",
              gap: 48,
              padding: "72px 0 88px",
              alignItems: "center",
            }}
          >
            <div style={{ display: "grid", gap: 24 }}>
              <span className="readout">Reproduction instrument · sample paper</span>
              <h1 className="display" style={{ fontSize: "clamp(48px, 7vw, 96px)" }}>
                Run the paper again. See what holds.
              </h1>
              <p style={{ fontSize: 18, lineHeight: 1.55, color: "var(--muted)", maxWidth: 520 }}>
                ResearchDex reads a computational paper, ties every detail to its page, runs the
                experiment in a sandbox and tells you plainly how close it came.
              </p>
              <div style={{ display: "flex", gap: 12 }}>
                <span className="cta">Log in</span>
                <span className="ghost">Create an account</span>
              </div>
            </div>
            <div className="panel corners" style={{ padding: 20, display: "grid", gap: 14 }}>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="readout">Claim → page 2</span>
                <span className="readout" style={{ color: "var(--accent)" }}>
                  ● quote verified
                </span>
              </div>
              <p style={{ fontSize: 15 }}>
                The 64-unit network reached 84.91 percent test accuracy.
              </p>
              <svg viewBox="0 0 400 40" width="100%" aria-hidden>
                <path
                  d="M10 5 C 120 5, 200 35, 390 35"
                  fill="none"
                  className="hairline"
                  strokeWidth="1.2"
                />
              </svg>
              <blockquote
                className="mono"
                style={{
                  margin: 0,
                  padding: 12,
                  borderLeft: "2px solid var(--accent)",
                  background: "color-mix(in oklab, var(--accent) 8%, transparent)",
                  lineHeight: 1.7,
                }}
              >
                “the network with 64 units reaches a test accuracy of 84.91 percent”
              </blockquote>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(3,1fr)", gap: 8 }}>
                {[
                  ["16", "quotes checked"],
                  ["10", "sandbox runs"],
                  ["5", "results compared"],
                ].map(([n, l]) => (
                  <div key={l} style={{ borderTop: "1px solid var(--line)", paddingTop: 8 }}>
                    <div className="display" style={{ fontSize: 34 }}>
                      {n}
                    </div>
                    <div className="readout">{l}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className="dx-wrap">
        <p className="dx-label">Study overview</p>
        <div style={{ display: "grid", gridTemplateColumns: "1.3fr 1fr", gap: 16 }}>
          <div className="panel corners" style={{ padding: 24, display: "grid", gap: 10 }}>
            <span className="readout">Result · policy 1.2</span>
            <h2 className="display" style={{ fontSize: 44 }}>
              Inconclusive
            </h2>
            <p style={{ fontSize: 16, color: "var(--muted)", maxWidth: 520 }}>
              There wasn&apos;t enough evidence to say whether the main results match. The wider
              network did beat the narrower one, as the paper says.
            </p>
          </div>
          <div
            className="panel"
            style={{ padding: 20, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}
          >
            {[
              ["16", "quotes verified"],
              ["11", "settings tracked"],
              ["10", "runs, 0 failed"],
              ["$0.09", "estimated cost"],
            ].map(([n, l]) => (
              <div key={l}>
                <div className="display" style={{ fontSize: 30 }}>
                  {n}
                </div>
                <div className="readout">{l}</div>
              </div>
            ))}
          </div>
        </div>
        <div style={{ marginTop: 16 }} className="panel">
          <div
            style={{
              padding: "14px 20px",
              display: "flex",
              justifyContent: "space-between",
              borderBottom: "1px solid var(--line)",
            }}
          >
            <span style={{ fontWeight: 600 }}>Pipeline</span>
            <span className="readout">live · 356 events</span>
          </div>
          <PipelineA />
        </div>

        <p className="dx-label">Result card</p>
        <div className="panel" style={{ padding: 24, display: "grid", gap: 12, maxWidth: 720 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <h3 style={{ fontSize: 16, fontWeight: 600 }}>Final test accuracy, 64 hidden units</h3>
            <span className="readout" style={{ color: "var(--warn)" }}>
              ◐ undetermined
            </span>
          </div>
          <div className="grid-bg" style={{ padding: 8 }}>
            <Interval
              stroke="var(--accent)"
              band="color-mix(in oklab, var(--ok) 20%, transparent)"
              paper="var(--ink)"
              ink="var(--ink)"
              muted="var(--muted)"
            />
          </div>
          <p style={{ color: "var(--muted)" }}>
            Our 5 runs averaged 86.74%, against the paper&apos;s 84.91%. The interval is too wide to
            call it a match or a miss.
          </p>
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- B: editorial science

function DirectionB() {
  return (
    <>
      <section className="dx-wrap" style={{ paddingTop: 40 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            borderBottom: "1px solid var(--rule)",
            paddingBottom: 10,
          }}
        >
          <span className="serif" style={{ fontWeight: 600, fontSize: 20 }}>
            ResearchDex
          </span>
          <span className="cap">Reproductions, read closely</span>
        </div>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0,1.4fr) minmax(0,1fr)",
            gap: 56,
            padding: "64px 0 72px",
          }}
        >
          <div style={{ display: "grid", gap: 28, alignContent: "start" }}>
            <h1 className="display" style={{ fontSize: "clamp(52px, 7.5vw, 112px)" }}>
              Does the paper <em>hold up</em> when you run it again?
            </h1>
            <p
              className="serif"
              style={{ fontSize: 22, lineHeight: 1.5, color: "var(--muted)", maxWidth: 560 }}
            >
              ResearchDex reads a computational paper, ties every detail to its page, runs the
              experiment in a sandbox and tells you plainly how close it came.
            </p>
            <div style={{ display: "flex", gap: 24, alignItems: "center" }}>
              <span className="cta">Log in</span>
              <span className="ghost">Create an account</span>
            </div>
          </div>
          <figure style={{ margin: 0, display: "grid", gap: 10 }}>
            <div
              className="panel"
              style={{ padding: 28, boxShadow: "0 30px 60px -30px rgb(0 0 0 / .25)" }}
            >
              <p className="serif" style={{ fontSize: 13, color: "var(--muted)" }}>
                Hidden layer width · p. 2
              </p>
              <p className="serif" style={{ fontSize: 17, lineHeight: 1.6, marginTop: 10 }}>
                …and{" "}
                <mark
                  style={{ background: "var(--accent-soft)", color: "inherit", padding: "0 2px" }}
                >
                  the network with 64 units reaches a test accuracy of 84.91 percent
                </mark>
                , and the network with 32 units reaches 66.94 percent.
              </p>
            </div>
            <figcaption className="cap">
              Fig. 1 — A claim and the sentence it came from (sample paper).
            </figcaption>
          </figure>
        </div>
      </section>

      <div className="dx-wrap">
        <p className="dx-label">Study overview</p>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 2fr",
            gap: 40,
            borderTop: "1px solid var(--rule)",
            paddingTop: 24,
          }}
        >
          <div>
            <p className="cap">The verdict</p>
            <h2 className="display" style={{ fontSize: 64, marginTop: 6 }}>
              Inconclusive.
            </h2>
          </div>
          <div style={{ display: "grid", gap: 16 }}>
            <p className="serif" style={{ fontSize: 22, lineHeight: 1.5 }}>
              There wasn&apos;t enough evidence to say whether the main results match. The wider
              network did beat the narrower one, as the paper says.
            </p>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(4,1fr)",
                gap: 0,
                borderTop: "1px solid var(--line)",
              }}
            >
              {[
                ["16", "quotes verified"],
                ["11", "settings tracked"],
                ["10", "runs"],
                ["5", "results compared"],
              ].map(([n, l]) => (
                <div key={l} style={{ padding: "14px 0" }}>
                  <div className="display" style={{ fontSize: 40 }}>
                    {n}
                  </div>
                  <div className="cap">{l}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
        <ol
          style={{
            display: "flex",
            gap: 0,
            listStyle: "none",
            padding: 0,
            marginTop: 32,
            borderTop: "1px solid var(--line)",
          }}
        >
          {STAGES.map((s, i) => (
            <li
              key={s}
              style={{
                flex: 1,
                padding: "12px 6px",
                borderRight: "1px solid var(--line)",
                fontSize: 12,
              }}
            >
              <span className="serif" style={{ fontStyle: "italic", color: "var(--muted)" }}>
                {i + 1}.
              </span>{" "}
              {s}
              <div
                style={{
                  height: 3,
                  marginTop: 8,
                  background: i < 9 ? "var(--accent)" : "var(--line)",
                }}
              />
            </li>
          ))}
        </ol>

        <p className="dx-label">Result card</p>
        <figure
          className="panel"
          style={{ padding: 28, display: "grid", gap: 14, maxWidth: 720, margin: 0 }}
        >
          <h3 className="serif" style={{ fontSize: 24, fontWeight: 500 }}>
            Final test accuracy, 64 hidden units
          </h3>
          <Interval
            stroke="var(--accent)"
            band="color-mix(in oklab, var(--ok) 18%, transparent)"
            paper="var(--ink)"
            ink="var(--ink)"
            muted="var(--muted)"
          />
          <figcaption className="cap">
            Our 5 runs averaged 86.74%, against the paper&apos;s 84.91%. The interval is too wide to
            call it a match or a miss.
          </figcaption>
        </figure>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- C: luminous glass

function DirectionC() {
  return (
    <>
      <div className="aurora" />
      <section
        className="dx-wrap"
        style={{ position: "relative", paddingTop: 96, paddingBottom: 80, textAlign: "center" }}
      >
        <span
          className="ghost"
          style={{ display: "inline-block", fontSize: 13, color: "var(--muted)" }}
        >
          Evidence-linked reproduction studies
        </span>
        <h1 className="display" style={{ fontSize: "clamp(48px, 7vw, 100px)", marginTop: 24 }}>
          Run the paper again.
          <br />
          <span className="grad">See what holds.</span>
        </h1>
        <p
          style={{
            fontSize: 19,
            lineHeight: 1.55,
            color: "var(--muted)",
            maxWidth: 620,
            margin: "24px auto 0",
          }}
        >
          ResearchDex reads a computational paper, ties every detail to its page, runs the
          experiment in a sandbox and tells you plainly how close it came.
        </p>
        <div style={{ display: "flex", gap: 12, justifyContent: "center", marginTop: 32 }}>
          <span className="cta">Log in</span>
          <span className="ghost">Create an account</span>
        </div>
        <div
          className="glass"
          style={{
            marginTop: 64,
            padding: 20,
            textAlign: "left",
            display: "grid",
            gridTemplateColumns: "repeat(11,1fr)",
            gap: 6,
          }}
        >
          {STAGES.map((s, i) => (
            <div
              key={s}
              style={{
                display: "grid",
                gap: 8,
                justifyItems: "center",
                fontSize: 11,
                color: "var(--muted)",
                textAlign: "center",
              }}
            >
              <span
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: 12,
                  background:
                    i < 9 ? "linear-gradient(135deg,var(--a1),var(--a2))" : "var(--glass)",
                  border: "1px solid var(--glass-line)",
                  boxShadow: i === 8 ? "0 0 24px var(--a2)" : undefined,
                }}
              />
              {s}
            </div>
          ))}
        </div>
      </section>

      <div className="dx-wrap" style={{ position: "relative" }}>
        <p className="dx-label">Study overview</p>
        <div style={{ display: "grid", gridTemplateColumns: "1.4fr 1fr", gap: 16 }}>
          <div className="glass" style={{ padding: 28, display: "grid", gap: 10 }}>
            <span style={{ fontSize: 13, color: "var(--muted)" }}>Result</span>
            <h2 className="display" style={{ fontSize: 48 }}>
              Inconclusive
            </h2>
            <p style={{ fontSize: 16, color: "var(--muted)" }}>
              There wasn&apos;t enough evidence to say whether the main results match. The wider
              network did beat the narrower one, as the paper says.
            </p>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            {[
              ["16", "quotes verified"],
              ["11", "settings"],
              ["10", "runs"],
              ["5", "compared"],
            ].map(([n, l]) => (
              <div key={l} className="glass" style={{ padding: 18 }}>
                <div className="display grad" style={{ fontSize: 36 }}>
                  {n}
                </div>
                <div style={{ fontSize: 13, color: "var(--muted)" }}>{l}</div>
              </div>
            ))}
          </div>
        </div>

        <p className="dx-label">Result card</p>
        <div className="glass" style={{ padding: 28, display: "grid", gap: 14, maxWidth: 720 }}>
          <h3 style={{ fontSize: 17, fontWeight: 600 }}>Final test accuracy, 64 hidden units</h3>
          <Interval
            stroke="var(--a2)"
            band="color-mix(in oklab, var(--a3) 22%, transparent)"
            paper="var(--ink)"
            ink="var(--ink)"
            muted="var(--muted)"
          />
          <p style={{ color: "var(--muted)" }}>
            Our 5 runs averaged 86.74%, against the paper&apos;s 84.91%. The interval is too wide to
            call it a match or a miss.
          </p>
        </div>
      </div>
    </>
  );
}

export default function Directions() {
  const { d, dark } = params();
  const Page = d === "A" ? DirectionA : d === "B" ? DirectionB : DirectionC;
  return (
    <div className={`dx d${d} ${dark ? "dark" : ""}`}>
      <Page />
    </div>
  );
}
