# Design direction: "Luminous instrument"

Flagship redesign, 12 Dec 2026. Explorations: `docs/design/explorations/{A,B,C}-{light,dark}.png`,
made on the dev-only route `/_dev/directions` (not in production builds). Each mocks the landing
hero, a study Overview and one Results card, using the committed sample paper ("Hidden layer
width") and its recorded study.

## The three directions, judged against the rubric

| | A. Precision instrument | B. Editorial science | C. Luminous glass |
|---|---|---|---|
| Next to Linear / Vercel / Stripe | Yes for identity: nobody else looks like a lab instrument. Flat, though: no depth | Beautiful type; reads as a magazine, not a product that runs things | The most immediate "wow", but the purple-to-cyan aurora and gradient headline read as a 2024–26 SaaS template |
| Focal point and hierarchy | Strong: condensed headline, one instrument panel | Strong: the serif headline | Strong, but the gradient text steals focus from the data |
| Fit with the subject | Best: measurements, intervals, readouts and ticks are the product's world | Good for papers, weak for sandboxes, runs and live state | Weak: the palette and glass say "AI startup", not "measurement" |
| Data and honesty | Readouts make every number look measured, which they are | Numbers become decoration | Gradient-filled numbers look like marketing figures |
| Dark theme | A showcase: luminous lines on a near-black graticule | An afterthought (ink on paper is the natural mode) | A showcase, but generic |
| Motion potential | Lines drawing, nodes lighting, counters ticking: all of it meaning real activity | Little | Lots, mostly ambient |
| Cost | Cheap: CSS dot grid, SVG lines | Cheap | backdrop-filter everywhere is expensive on phones |

**Chosen: A as the base, with C's depth used sparingly** (a deliberate hybrid). The product is an
instrument that measures papers, so the interface looks like one: a graticule behind data, tick
rulers, mono readouts, thin luminous lines. From C it takes only what adds depth without
shouting: an aurora in the cool instrument colours (cyan, blue, a trace of violet) behind the
landing hero and page headers, glass for surfaces that float (sticky header, command menu,
menus, dialogs, toasts), and glow for the one thing that is active. B gives the figure caption
("Sample paper, page 2") and its restraint about one memorable thing per screen.

What was rejected, and why: B's serif (a second display family would fight the condensed
grotesk); C's purple-led palette and gradient-filled numbers (numbers stay ink, so they read as
measurements, not slogans); glass on ordinary cards (cost, and contrast on phones).

## Concept

The evidence thread is the signature: a thin luminous line from a claim to the sentence on the
page it came from. The same line, drawn between pipeline stages, shows work flowing. Lines only
glow or move when something real is happening or has just been verified.

## Type

| Role | Face | Notes |
|---|---|---|
| Display | **Bricolage Grotesque** (variable, `wdth` 75–100, `wght`) | Headlines at `wdth` 82, weight 700–760, tracking −0.035em, line-height 0.95. Characterful, slightly condensed: the "instrument label" voice. Only for h1, hero headlines, the verdict word and key-number tiles |
| UI | **Inter** (variable; already shipped) | Everything else. Invisible on purpose; the personality lives in display and mono |
| Mono | **Martian Mono** (variable, `wdth`, `wght`) | Numbers, readouts, quotes, code. Readout labels at `wdth` 80, `all-small-caps`, +0.06em. Code at `wdth` 75 |

Fonts are self-hosted through Fontsource, `font-display: swap`, unicode-range subsets (a browser
downloads only Latin). IBM Plex Mono is removed (Martian replaces it).

Scale (rem, display uses the display face): 0.75 · 0.8125 · 0.875 (body) · 0.9375 · 1.0625 ·
1.25 · 1.5 · 1.875 · display 2.5 · 3.5 · 4.5 · clamp(3rem, 7vw, 6.5rem) for the landing hero.

## Colour

Both themes are first-class; dark is the showcase. Contrast figures are WCAG ratios on the
surface colour.

| Token | Light | Dark |
|---|---|---|
| canvas (`paper`) | `#eef2f3` | `#060a0c` |
| surface | `#ffffff` | `#0b1215` |
| raised | `#f7f9fa` | `#0f181b` |
| line / line-strong | `#dbe2e4` / `#c7d1d4` | `#1a262b` / `#26363c` |
| ink | `#0c1417` (18.6:1) | `#e6f0f2` (16.3:1) |
| muted | `#4b5b61` (7.1:1) | `#93a6ac` (7.5:1) |
| accent (signal) | `#00707d` (5.8:1) | `#4fdde8` (11.6:1) |
| accent 2 (spectral blue) | `#1f5fd6` | `#74adff` |
| accent 3 (trace violet) | `#6a4fd8` | `#a493ff` |

**Signature gradient** (`--gradient-signal`): accent → accent 2 → accent 3 at 100°. Used for the
primary call-to-action's animated border, at most one headline phrase per page, the pipeline's
active edges, and the logo mark. Every stop passes AA as large text on its background in both
themes (lowest: light `#6a4fd8` 5.0:1 on canvas; all ≥ 5:1, so they pass AA even as body text).

Semantic colours keep their meaning and are never decoration: success green only for matched
results, danger red for failed or missed, warning amber for "our assumption" and partial,
info blue for estimated and fitted. A Failed verdict is red in every treatment, including the
hero.

## Surfaces and elevation

1. **Canvas** with a fine SVG grain (2–3% opacity), never under text blocks at higher opacity.
2. **Surface** cards: 1 px line, radius 12, a hairline top highlight in dark (`inset 0 1px 0 rgb(255 255 255 / 4%)`).
3. **Data areas** (charts, pipeline, run grid): a dot graticule (`radial-gradient`, 20 px pitch) on raised.
4. **Floating** surfaces (sticky header, command menu, menus, dialogs, toasts, tooltips): glass,
   `backdrop-filter: blur(16px) saturate(1.4)` over a 72–85% opaque fill, so text contrast holds
   even where blur is not supported (the fill alone passes AA).
5. **Active** element: a 1 px accent border and a soft accent glow (`0 0 0 1px`, `0 0 24px -6px`).

Radius: 6 (inputs, buttons, small chips), 12 (cards), 16 (hero panels, dialogs), full (pills).
Instrument corners (two 10 px accent brackets) mark the hero panel of a page, nowhere else.

Shadows (light): hairline + soft drop (`0 1px 2px / 6%`, `0 12px 32px -12px / 18%`). Dark: deeper,
plus glow for active only.

## Spacing

4 px base (Tailwind). Rhythm: 8 inside controls, 16 inside cards, 24 between cards in a bento,
48–64 between page sections, 96–128 between landing sections.

## Motion

| Use | Duration | Easing |
|---|---|---|
| Press, hover colour | 120 ms | `cubic-bezier(0.2, 0.8, 0.2, 1)` |
| Menus, tooltips, tab indicator | 200 ms (indicator: spring stiffness 500, damping 40) | out-expo `cubic-bezier(0.16, 1, 0.3, 1)` |
| Dialogs, sheets, page and tab transitions | 280 ms | out-expo |
| Evidence thread drawing, counters | 600–900 ms | out-expo |
| Aurora drift | 24 s, alternate | ease-in-out |

Stagger 40 ms, capped at 8 items. Buttons press with a spring to scale 0.97. Pulses only while a
stage or run is really running. `prefers-reduced-motion: reduce` turns off parallax, counters
(final value shown), loops, aurora drift, thread drawing and staggers; colour changes stay.

## Iconography

Lucide at 1.75 px stroke, 16 px in controls, 20 px in headers. Pipeline stages get their own
icons. Status is never colour alone: icon + word.

## Signature motifs (where each is used)

| Motif | Where |
|---|---|
| Aurora (cool, slow) | landing hero, page headers (study, list, evaluation), login art |
| Grain | canvas, landing |
| Graticule (dot grid) | pipeline canvas, charts, run grid, code gutter, landing illustration |
| Tick ruler | top of hero panels and page headers |
| Evidence thread | landing sample, Overview summary, paper tab, evidence page |
| Glass | header, command menu, menus, dialogs, toasts |
| Glow | active card, focused input, running pipeline node, primary CTA border |
| Counters | key-number tiles, evaluation tallies (always to the real value) |
| Mono readouts | labels on tiles, run cells, pipeline node counts |
