# Layout Rules

Layout geometry and the QA checklist.

### 1. Canvas and coordinate budget

Default canvas `1400 × 940`, border inset 20.

| Zone | y range | Contents |
|---|---|---|
| Title | 40–95 | Title, subtitle, NOT FOR CONSTRUCTION stamp |
| Upper process | 110–290 | High-elevation lines, top nozzles, upper control clusters |
| Equipment | 300–640 | Main vessel |
| Lower process | 650–780 | Bottom outlets, drains, condensate |
| Notes | 800–860 | Design basis |
| Legend | 875–900 | Legend row, revision identifier |

Scale up proportionally for wider units. Keep at least 40 px of clear space around the sheet border.

### 2. Bands and corridors

Every horizontal run gets its own y (an **elevation band**). Every vertical run gets its own x (a **corridor**). Two lines that share a band or corridor either overlap or force a crossing.

Keep at least 30 px between adjacent bands so labels fit between them, and at least 25 px between adjacent corridors so parallel lines read as two.

**Collinear segments read as one line.** Two signal legs at the same y with a gap between them look like a single continuous run. Offset one by at least 20 px even when they do not touch.

### 3. Eliminating crossings

In priority order:

1. **Re-order elevations.** If line A connects lower on the vessel than line B, put A at a lower elevation for its whole run. Most crossings disappear here.
2. **Move the source.** Route a line in from the top or the opposite side.
3. **Relocate the instrument.** Placing a controller on the same side as its transmitter usually removes two crossings at once.
4. **Line jump.** Only when 1–3 all fail. Draw a semicircular hop on one line:
   ```
   M {x-14},{y} A 14 14 0 0 1 {x+14},{y}
   ```
   Break the underlying path either side of the hop.

Signal lines crossing process lines is acceptable P&ID practice and needs no jump, but avoid it when a small reroute will do. Signal lines crossing *each other* looks careless — reroute.

### 4. Collision geometry

Do not carry symbol bounding boxes in your head. Run the check:

```bash
python3 scripts/check_layout.py out.svg
```

It reads each symbol's real frame, applies the transform it was placed under, and
reports:

| Finding | What it means |
|---|---|
| symbols overlap | two symbols share space |
| label over symbol | a tag is buried under a symbol |
| label under a line | a tag is buried under a pipe, signal, or lead |
| line ends in open space | an arrowhead pointing at nothing — usually left behind by a reroute |
| line crosses X to reach its own connection | the pipe approached the nozzle from the wrong side and ran over the equipment |
| line at the sheet boundary with no destination label | an unlabelled stub |
| loose fit | a fixed-aspect symbol centred in a box shaped nothing like it |
| outside the border | anything off the sheet |

Exit code is the number of findings.

It is a screen, not a proof: axis-aligned boxes only, so it cannot see a pipe
threaded through a gap, and it has no opinion on whether you picked the right
symbol or drew the right process. On the first pass of the shipped example it
returned zero findings while a control valve sat off its own line and a vapour
return ran through a pump. Passing it does not replace looking at the render.

The two extents it cannot derive, which you still estimate by hand:

| Object | Extent |
|---|---|
| Pipe | `y±(stroke/2)`, plus ~10 for the arrowhead at the end |
| Text | width ≈ `0.55 × font_size × chars` regular, `0.6 ×` bold; height ≈ font_size; baseline is the *bottom* |

Tags that belong on top of a symbol — an instrument tag in its balloon, a level
label in its vessel — are drawn with `txt(..., inside=True)` so the check does not
report them. Use that flag only for text that is genuinely meant to sit there.

**Distances that must be constant across the sheet.** Repetition is what makes a
drawing read as drafted rather than assembled, and each of these has a primitive
that enforces it — use the primitive rather than the number:

| What | Constant | Enforced by |
|---|---|---|
| Impulse lead, tapped surface to balloon edge | `LEAD_LEN` (36) | `d.tap()` |
| Equipment body edge to its tag block | `TAG_OFFSET` (16) | `d.equip_tag(of=…)` |
| Valve, fitting or trap body edge to its tag | `TAG_OFFSET` (16) | `cvalve`, `manual_valve`, `inline`, `steam_trap` |
| Line stub out of a nozzle before it may turn | `stub` (24) | `d.route()` |

A lead must also be **straight and along one axis**. Diagonal leads are the most
visible symptom of a balloon placed by eye and connected afterwards; `tap()`
places the balloon from the tap, so the lead cannot come out diagonal.

A valve tag goes on the side the actuator is **not** on, since that side carries
the stem and the signal. That is automatic — do not pass `tag_dy`.

When a tag or balloon collides with something, move it *along* its edge (`along=`
on an equipment tag, `tag_dx=` on a valve or trap) or pick a different side. Do
not shorten or lengthen the standard distance to make room, and step only as far
along as it takes to clear — a tag pushed well past the obstruction is as hard to
attribute as one that is overlapping it.

**Label placement rules:**
- A line label sits above its pipe with the baseline at least `bubble_radius + 10` above the pipe centerline. A label at `y_pipe − 22` will collide with the first balloon; `y_pipe − 32` clears it.
- Equipment tags go in dead space, checked against any line dropping from the equipment.
- Destination labels at a sheet edge are right-anchored at the border and must clear the last valve or balloon on that line. This is the single most frequent late-stage collision.
- Annotations next to a controller go on the side with no signal legs.

**Font size changes break layouts.** Text width scales linearly, so bumping a 13-character label from 11 to 13 adds ~15 px. After any font change, re-check every right-anchored and centered label.

### 5. Placing symbols

Symbols are loaded from `assets/symbols/`, never hand-drawn. That removes the
whole class of defects this section used to warn about — merged bowties, blobbed
impellers, nozzles floating off the shell — because the geometry is authored once
and the connection points are declared in the file.

**Route port to port; never write a path by hand.** Every connection point knows
its position *and the direction it faces*, so `route()` leaves one nozzle and
enters the other along their own axes:

```python
v = d.vessel(560, 300, 800, 640, level=470)
d.route(v['side-upper'], hx['shell-in'], d.RUST, via=[(None, 420)])
d.loop(tic['bottom'], cv['signal'])      # controller output onto the actuator
```

A `via` of `(None, y)` pins the run to an elevation band and `(x, None)` to a
corridor — which is how the band-and-corridor plan above becomes code rather than
a good intention.

**Unused nozzles are not drawn, and this is automatic.** Equipment publishes
every nozzle it has so a drawing can choose; only the ones a line actually lands
on get drawn. `d.symbol()` defers rendering, `route()`, `loop()`, `lead()` and
`tap()` mark the ports they touch, and `save()` draws each symbol with just those.

So a reflux drum used for one inlet and one draw-off shows two nozzles, not four.
Spare nozzles exist on the real vessel, but a stub with nothing on the end of it
reads as a line someone forgot to finish.

Nothing to remember while drawing — but if you place a symbol through
`symbols.place()` directly you bypass it, so don't, unless you pass
`keep_nozzles=` yourself. `python symbols.py --check` reports any equipment whose
nozzles are not individually grouped and therefore cannot be pruned.

**Symbols are fixed aspect ratio.** `box=` fits and centres; it never stretches.
Ask for a box near the symbol's own proportions or it sits small in the middle of
the space with slack around it — which `check_layout.py` reports as a loose fit.

**Draw order is load-bearing.** Emit in this sequence:

1. Equipment
2. External process pipes
3. Vessel internals — coils, dip pipes, spargers, baffles
4. Equipment details
5. Instrument balloons and valves last

Balloons and valves come last so the opaque white in their `pid-bg` shapes hides
the pipe behind the tag — that is what lets an inline element sit on its own line
without a stroke running through the text. This is also why the sheet is
light-only: the trick depends on the fill being opaque and lighter than the ink.

### 6. QA checklist

Run `check_layout.py` first — it clears the mechanical items in one pass. Then run
this against the rendered PNG, not the code, for everything a bounding box cannot
judge. Zoom into every dense cluster at 3200 px.

**Text**
- [ ] Every label fully readable, nothing under a line, balloon, valve, or vessel
- [ ] No label overlaps another label
- [ ] Nothing smaller than 8.5
- [ ] Text inside the vessel does not collide with the agitator shaft, coil, or level line
- [ ] Destination labels clear the last symbol on their line
- [ ] All text is `<text>`, not paths

**Process lines**
- [ ] Zero process-to-process crossings, or a proper jump where unavoidable
- [ ] Every line terminates at a nozzle or a labeled arrow, never in space
- [ ] Arrowheads land at the vessel wall, not inside it
- [ ] No stray arrowheads mid-run
- [ ] Nozzles on flat wall sections
- [ ] Nozzle elevations physically correct against the liquid level

**Symbols and connections**
- [ ] `check_layout.py` reports zero findings
- [ ] Every symbol is from the library — nothing hand-drawn inline
- [ ] The symbol chosen is the right one, not just the nearest available
- [ ] Every line is `route()` between two ports; no hand-written pipe paths
- [ ] Every controller output is `loop()` onto the valve's `signal` port, and the
      arrowhead visibly touches the actuator
- [ ] No line runs over the equipment it connects to
- [ ] Nothing sits small and centred in an oversized box (a loose-fit finding)
- [ ] One draw-off per vessel service; branches are tees on the header, not
      second nozzles
- [ ] Every impulse lead is straight, along one axis, and the same length as
      every other lead on the sheet
- [ ] Every equipment tag is the same distance off its body, and it is obvious
      which equipment each one names
- [ ] Internal detail lines up with the nozzles it serves — an exchanger bundle
      drawn off its own inlet elevation reads as disconnected from the stream

**Instruments and loops**
- [ ] Every loop closed: measurement, controller, final element
- [ ] Every signal leg has exactly one arrowhead, pointing correctly
- [ ] Cascade legs labeled as remote setpoint
- [ ] Controllers drawn as shared-display, field instruments as plain circles
- [ ] Loop numbers consistent across each loop
- [ ] Tag letters match the function drawn: anything with a signal line leaving it is a
      transmitter (FT/LT/PT/TT), not an indicator (FI/LI/PI/TI)
- [ ] No two valve tags share an x corridor across different loops
- [ ] Every instrument drawn is connected to something
- [ ] Multiple legs into one controller land on different ports
- [ ] Failure position shown on control valves
- [ ] No signal-to-signal crossings

**Sheet**
- [ ] Legend matches the line types actually used, and only those
- [ ] NOT FOR CONSTRUCTION present
- [ ] Design basis present
- [ ] Equipment tags centered on their equipment
- [ ] Nothing outside the border

### 7. Revision discipline

Keep the generator script. When the user asks for a change, edit the script and re-render rather than patching the SVG, unless the user has hand-edited the SVG themselves — in that case patch the SVG with exact string replacements and assert each one matched, so a silent no-op cannot slip through.

Bump the revision identifier on each delivered version.

After any change, re-run the full checklist. Moving one element commonly breaks a label two zones away.
