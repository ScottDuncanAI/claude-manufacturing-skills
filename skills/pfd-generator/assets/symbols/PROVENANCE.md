# Provenance and licensing

**These symbols are licensed CC0-1.0** — public domain dedication, no attribution
required. The rest of this repository is MIT. The symbols are deliberately the more
permissive of the two: the point of drawing them from scratch was to give engineers
a symbol set they can use anywhere without asking anyone.

Every SVG under this directory was authored from scratch as raw path data. No file was
traced, converted, imported, or copied from ISA-5.1, ISO 10628, any vendor symbol
library, any CAD block set, or any stencil download.

What is being reproduced is the *convention* - a circle means an instrument, two
triangles apex to apex mean a valve, a spring on a stem means spring loaded. Those are
functional conventions, and a convention is what a standard exists to communicate.
What the standards bodies own is their published documents: the text, the tables, the
page layout, and the specific artwork as drawn and typeset in those documents. None of
that is here.

Practical rules for keeping it that way as the library grows:

1. Draw from the definition, not from a picture. Write the coordinates, then render and
   look at it. Never trace over a downloaded image, and never run a PDF or DWG through
   an SVG converter.
2. Do not copy standard text. Do not paste clause language, symbol tables, or the
   standard's own descriptive wording into `<desc>` or documentation. Paraphrase.
3. Do not imply endorsement. "ISA-5.1 inspired" or "follows ISA-5.1 conventions" is
   fine. "ISA-5.1 compliant", "certified", or using an ISA or ISO logo is not.
4. Keep vendor libraries out of the repo entirely, including as reference material in a
   scratch folder.
5. Attach a license. Declaring one signals the work is original and tells downstream
   users what they can do.

This is engineering practice, not legal advice. If the library becomes commercially
significant, have counsel look at it.

## File contract

Adding a symbol means matching what is already here. `python ../../scripts/symbols.py
--check` enforces the parts that can be checked automatically; the rest is on you.

- Root `<svg>` carries `viewBox="0 0 W H"` with matching `width`/`height`, and
  `color="#343a46" fill="none" stroke="currentColor"`.
- `data-symbol` equals the path under `assets/symbols/` without the extension.
- Connection points are `data-anchor-<name>="x,y"` on the root, one attribute each.
  A symbol with no anchors is a bug: everything either connects to a pipe or stacks
  on a valve stem.
- Valve bodies and actuators share one frame: process line at `y=32`, faces at
  `x=4` and `x=44`, stem anchor at `(24,20)`. Actuators live in the `y=0..20` strip
  so a body and an actuator overlay with zero translation.
- Geometry sits in the positive quadrant with at least 4 units of margin, and carries
  no `transform` — transforms belong to `place()` and `compose()`.
- Vessels declare `data-shell="x0,y0,x1,y1"` for the straight shell, so a liquid level
  can be clipped to it instead of running across head curvature, and so a lead taps
  the wall rather than the frame.
- Each nozzle's stub and flange go in their own `<g data-nozzle="name">`, matching an
  anchor name. That is what lets a drawing omit the nozzles nothing connects to; a
  vessel drawn with spare stubs hanging off it looks unfinished. `--check` reports
  any multi-nozzle equipment that has not been grouped this way.
- No baked-in tag text. The `M` on the motor actuator and the `S` on the solenoid are
  symbol identity and stay; instrument tags are drawn on the sheet so they remain
  editable and per-instance.
- `<title>` and `<desc>` are required. Write the `<desc>` for the engineer choosing the
  symbol: what it is for, and the mistake people make with it.

## Rendering note

Ink is `currentColor`. The root carries `color="#343a46"` as a presentation attribute so
rasterizers that ignore CSS still render correctly. Occluding shapes carry both
`class="pid-bg"` and a literal `fill="#ffffff"` for the same reason.

Each file embeds a small `<style>` block so it previews correctly on its own. The loader
strips it — the sheet supplies one copy for the whole drawing. Do not rely on it at
composition time.

The sheet is light-only by design. Balloons and valves hide the pipe behind them with
opaque white fill, and that occlusion inverts on a dark background, so the earlier
`@media (prefers-color-scheme: dark)` rules were removed rather than left to break a
drawing that gets printed or pasted into a deck.
