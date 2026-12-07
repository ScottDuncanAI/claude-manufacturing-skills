---
name: pfd-generator
description: Generate a conceptual PFD (process flow diagram) as an editable SVG, along with the Python script that produced it. Use when the user describes a process and asks to draw, diagram, sketch, or visualize it as a flow diagram; when they ask for a PFD, a control loop drawing, or a cascade control sketch; or when they ask to edit an existing PFD SVG. For a P&ID (piping and instrumentation diagram) showing every valve, vent, drain and instrument, use the pid-generator skill instead if it is installed. Does not size equipment or relief devices and does not perform hazard analysis.
---

# PFD Generator

Produce a conceptual PFD as a hand-authored SVG that a process engineer would accept: correct process flow, correct ISA instrumentation, closed control loops, and a layout with zero collisions and zero crossed process lines.

The output is judged by an engineer who will spot a backwards arrowhead, a steam coil above the liquid level, or a label sitting under a balloon. Accuracy and legibility rank above speed.

### Non-negotiable output rules

1. **No hidden text.** Every label must be fully readable. Nothing may sit under a line, balloon, valve, vessel, or another label.
2. **No crossing process lines.** Solve crossings by re-planning elevations, not by drawing over. If one is truly unavoidable, draw a proper line jump (semicircular hop).
3. **Control loops must be complete and directional.** Every loop is measurement → controller → final element, with an arrowhead on each leg. A signal line without an arrowhead is a defect.
4. **Text is real `<text>`, never glyph paths or outlines.** The user must be able to edit labels in a text editor. Never emit a matplotlib/Illustrator-style SVG where *letters* are `<use>` or `<path>` references. This rule is about letterforms only — symbols are `<g>` groups of real geometry, which is what the library emits and is exactly what keeps the file editable in Illustrator and PowerPoint.
5. **Symbols come from the library, never from hand-drawn coordinates.** `assets/symbols/` holds all 50. If a shape is missing, say so and pick the nearest one — do not invent geometry inline.
6. **Minimum font size 8.5.** Tag text 10–11.5, line labels 11–13, title 20–22. Nothing smaller than 8.5 survives a slide deck.
7. **Elevations must be physically true.** See Rule of elevation below.

### Workflow

#### 1. Read the description and fill the gaps

A process description almost always underspecifies the drawing. Before drawing, resolve:

- What is the controlled variable, and what is the final control element?
- Are any loops cascaded? Which is master, which is slave?
- Where does each stream enter and leave the vessel (top, bottom, side; above or below liquid level)?
- What is the heating/cooling medium and its return path?
- Any redundant or voting instruments?

Ask at most 2–3 questions, and only for things that change the drawing. For anything minor, make a defensible engineering assumption and state it in the response afterward. Do not stall the drawing over detail that can be noted as an assumption.

#### 2. Plan the layout on paper before writing any SVG

Write out the coordinate plan first. This step is what prevents rework.

- Choose a canvas. Default `1400 × 940`, landscape, with a hairline border inset 20.
- Place the main vessel/equipment roughly centered, e.g. `x 560–800, y 300–640`.
- Assign each horizontal run its own **elevation band** (a y value), and each vertical run its own **corridor** (an x value). Two lines sharing a band or corridor is how crossings happen.
- List every label with its anchor point and estimated width, and check it against the bounding box of every nearby symbol. Estimate text width as `0.55 × font_size × character_count` for regular and `0.6 ×` for bold. This is approximate — the render check in step 4 is the real verification.

**Rule of elevation.** Lay out by physics first, then aesthetics:
- Gravity drains and bottoms products leave the bottom head.
- A submerged coil or sparger enters *below* normal liquid level.
- A free-fall or splash-fill inlet enters *above* level, usually through a top nozzle.
- Vents, relief, and vapor lines leave the top.
- Nozzles land on flat wall sections, never on a corner radius.
- If two supply lines both come from the left, put the one that connects lower on the vessel at a lower elevation the whole way. That alone removes most crossings.

#### 3. Generate the SVG from a parametric script

Write a Python script that emits the SVG. Never hand-type raw SVG for a full drawing.

Every drawing goes through at least three revisions. A script with named coordinates makes "shift the steam header down 40" a one-line change; hand-typed SVG makes it a rewrite.

Emit in this order: equipment, external pipes, equipment details, then balloons and valves last — their white fill is what hides the pipe running behind a tag. Balloons drawn before pipes get a line through the tag.

**Never write a pipe path by hand. Route port to port.** Every equipment and valve method returns its connection points, and each one knows which way it faces:

```python
v    = d.vessel(560, 300, 800, 640, level=470)   # -> ports: top, bottom, side-upper…
pump = d.pump(700, 800)
d.route(v['bottom'], pump['suction'], d.BLUE, via=[(None, 760)])
```

`route()` leaves each nozzle along the way it faces and lands exactly on the other, so three whole classes of defect cannot happen: a line stopping one band short of the nozzle centre, a line crossing the equipment it was meant to connect to, and an arrowhead left pointing into space. `via` pins a run to a planned band `(None, y)` or corridor `(x, None)`; `jumps=[(x, y)]` emits a line hop and the break in the path together.

**Controller outputs go through `loop()`, onto the valve's own signal port:**

```python
cv = d.cvalve(620, 400, "TV-101", fail="FC", actuator="above")
d.loop(tic['bottom'], cv['signal'])              # arrow lands ON the actuator
```

`cvalve()` and `manual_valve()` return a `signal` port taken from the actuator symbol. Aiming an output at a coordinate you worked out by eye is how every signal arrow on a sheet ends up stopping just short of its valve — a defect a reviewer spots immediately.

**Transmitters go on with `tap()`, tags with `equip_tag(of=…)`.** Both exist so that distance is a constant, not a decision:

```python
d.tap((760, 178), 'down', 'FT', '203')          # off a pipe
d.tap(drum['shell'], 'left', 'LT', '202', y=500) # off a vessel wall
d.equip_tag('V-201', service='REFLUX DRUM', of=drum, side='below')
```

`tap()` places the balloon first and draws the lead to it, so every lead is straight, along one axis, and exactly `LEAD_LEN` long. Placing a balloon by eye and then drawing a line to it is what produces diagonal leads of assorted lengths — the single thing that most makes a sheet look amateur.

`equip_tag(of=…)` sits `TAG_OFFSET` from the equipment body. **To clear an obstruction change `side`, or slide along that edge with `along=` — never change the distance.** A tag that drifts is a tag whose owner a reader has to guess.

Use `d.pipe()` / `d.sig()` / `d.lead(x1,y1,x2,y2)` with raw coordinates only for something genuinely irregular, and say why in a comment.

Two things to know about sizing. Symbols have a fixed aspect ratio, so `vessel(x0, y0, x1, y1)` and `symbol(id, box=…)` **fit** into the box and centre what is left over rather than stretching. Ask for a box near the symbol's own proportions; `check_layout.py` reports it when you do not. And `cvalve(actuator='below')` mirrors the valve about the process line, which moves the actuator and the stem but leaves inlet and outlet exactly where they are.

`scripts/symbols.py` loads the 52 symbols; `python symbols.py` lists every id with its anchors. `scripts/pid_lib.py` wraps the common ones — `bubble`, `cvalve`, `manual_valve`, `inline`, `vessel`, `pump`, `steam_trap`, `agitator`, plus `pipe`, `sig`, `lead`, `line_jump`, `txt`, `title`, `notes`, `legend`, `equip_tag`, `design_basis`, `revision` — and `d.symbol(id, box=…)` reaches everything else. Read `references/symbol-index.md` to choose a symbol, `pid_lib.py` before writing the script, `references/isa-conventions.md` for tag rules, and `references/layout-rules.md` for the layout geometry.

#### 4. Render, look at it, and fix — then repeat

**This step is mandatory and is the difference between a passable drawing and a professional one.** Do not deliver a P&ID you have not looked at.

Run the machine check first — it is instant and catches what is tedious to see by eye:

```bash
python3 build_pid.py
python3 scripts/check_layout.py out.svg
```

It reports symbol collisions, labels buried under a symbol **or under a line**, lines ending in open space, lines crossing a symbol to reach their own connection, boundary stubs with no destination label, and symbols fitted into a badly shaped box. Exit code is the number of findings.

Then render and actually look at it. `pid_lib.render()` tries each renderer installed on the machine and picks the best available, so this one call works everywhere:

```python
from pid_lib import render
render('out.svg', 'preview.png', width=1680)
```

It tries `cairosvg` first, then **headless Chrome or Edge**, then `svglib`. Chrome matters: `cairosvg` needs native Cairo that pip does not supply on Windows, and a browser is a real rendering engine that honours markers and CSS, so it is the faithful fallback there and needs nothing installed.

**`svglib` — the last resort — does not draw arrowheads.** Arrowheads are SVG `<marker>` elements and it does not support them; geometry, dashes, fonts and colors are faithful but every arrowhead silently disappears. If `render()` reports it fell through to `svglib`:

- Use the preview for what it is good at: collisions, overlaps, hidden text, elevations, crossed lines.
- **A missing arrowhead there is a rendering artifact, not a defect.** Do not "fix" it — chasing it adds duplicate arrows to a drawing that was already correct.
- Verify directionality from the SVG source instead: every `sig()` and every `pipe(..., arrow=True)` emits a `marker-end`. Check each control loop leg has one.
- Say in your final response that the preview lacked arrowheads and that directionality was confirmed from the source.

If no renderer is available at all, deliver the SVG and state plainly that you could not view it and it has not been visually checked. An unchecked drawing presented as a checked one is the worst outcome this skill can produce.

`check_layout.py` is a screen, not a proof. It works on axis-aligned boxes, so it cannot see a pipe threaded through a gap or a symbol that is simply the wrong one. Passing it does not replace looking at the drawing.

Then open `preview.png` as an image (the Read tool in Claude Code, the `view` tool on claude.ai) and **run the visual pass below**. Do not summarise it as "looks good" — answer each question, out loud, naming what you saw. A vague look is how a valve that sits off its own line survives a review.

**The visual pass.** The checker measures geometry; this pass judges meaning, which is the part no bounding box can reach.

1. **Follow every stream with your eye, source to destination.** Say where each one starts and ends. A line that cannot be traced end to end is either broken or crossing something.
2. **Check each arrowhead individually.** Is it *touching* the thing it points at, on the side flow actually enters, and the same colour as its line? Controller output arrows are the ones that most often stop short.
3. **Check every transmitter and gauge touches its equipment.** A lead ending a few pixels clear of a shell looks deliberate at full-sheet scale and wrong at 3200 px.
4. **Read each tag and name what it labels.** If you hesitate over which symbol a tag belongs to, so will the reader.
5. **Count the streams into and out of every vessel.** Does the balance close? Is there one draw-off per service, with branches as tees rather than extra nozzles?
6. **Look at every line intersection.** Crossing with a jump is fine; crossing without one is a defect; two lines merging where you meant a branch is worse.
7. **Ask whether the process is right**, not just the drawing: elevations against liquid level, fail positions against consequence, whether a pump is drawing from somewhere it can.

Then crop and zoom the dense areas — control clusters, the vessel interior, instrument stacks, and **every nozzle and arrowhead** — at 3200 px wide. A three-pixel gap between an arrow and a valve is invisible at full-sheet scale and obvious when zoomed:

```python
from PIL import Image
im = Image.open('z.png'); sx = 3200/1400
im.crop((int(x0*sx), int(y0*sx), int(x1*sx), int(y1*sx))).save('zoom.png')
```

Run the checklist in `references/layout-rules.md` against what you see. Fix and re-render until **both** the checker and the visual pass are clean. Expect 2–4 rounds.

The two nets catch different things, and neither alone is enough. The checker is deterministic and cheap, so it runs first and every time; it cannot tell you a symbol is the wrong one or that a pump draws from nowhere. The visual pass sees meaning; it is not repeatable, so it must never be the only thing standing between a defect and the user. Common defects caught only by looking:
- A symbol drawn from bad coordinates (two triangles merging into one blob)
- A label overlapping the first balloon on its line
- An arrowhead landing on the wrong side of a symbol
- Two collinear signal segments reading as one continuous line
- A label that fits at font 11 but collides after the user bumps it to 13

#### 5. Deliver

Save the SVG where the user can reach it and present it: use the path they asked for, otherwise the current working directory — or `/mnt/user-data/outputs/` when that directory exists (claude.ai). Keep the generator script alongside it, and mention it exists — the user will want revisions.

In the response, state briefly:
- Engineering assumptions made
- Anything in the description that could not be drawn and why
- Any design concern noticed while drawing (e.g. free-fall entry will entrain air; a bottom outlet with no isolation valve). Flagging these is a large part of the value.

### Instrumentation, condensed

Full detail in `references/isa-conventions.md`. The rules that matter most:

- **Balloon type encodes location.** Plain circle = field mounted (`bubble()`). Chord line = panel mounted (`panel=True`). Circle in a square = DCS / shared display (`shared=True`). Diamond in a square = logic solver, for interlocks and trips (`plc=True`). Getting this wrong makes controllers look like local gauges, or puts a trip in the regulatory layer.
- **Tag = function letters + loop number.** First letter is the measured variable (F, L, P, T, A), following letters the function (I indicator, C controller, T transmitter, V valve). Every element of one loop shares a loop number: `TIC-101`, `TI-101`, `TV-101`.
- **Signal lines are dashed, process lines are solid and heavier.** Distinguish by weight and dash, and put both in the legend.
- **Arrow direction is semantic.** Into the controller = measurement. Out of the controller = output. A cascade master's output arrows into the slave controller and is labeled as a remote setpoint.
- **Show valve failure position** (FC, FO, FL) next to each control valve tag. It is one of the first things a reviewer looks for.
- Controllers can carry one short tuning or action note (e.g. "direct acting"), placed in dead space, never on a line.

### Sheet furniture

Include unless the user says otherwise:

- Title and one-line subtitle naming the service and the control scheme
- `NOT FOR CONSTRUCTION` stamp in red outline, top right — mandatory on any conceptual drawing
- Legend covering exactly the line types used, and no others
- Design basis note (duty, flows, residence time, valve position at design) — this is what makes the drawing defensible in a review
- Revision identifier

Also state, in the drawing or the response, what a conceptual P&ID deliberately omits: relief devices, isolation and drain valves, vents, line numbers, insulation and tracing, and equipment sizing. Without that note a reader may assume the scope is complete.

### Style

Restrained engineering palette, not a marketing graphic. Working defaults:

| Element | Color | Weight |
|---|---|---|
| Process liquid | `#1d4e89` | 2.4 |
| Steam / condensate | `#a34a28` | 2.4 |
| Instrument signal | `#50565f` | 1.35, dash `7,5.5` |
| Equipment outline | `#343a46` | 1.6–2.2 |
| Body text | `#111418` | — |
| Secondary text | `#5a6472` | — |
| Vessel shell / liquid | `#f7f8fa` / `#dce8f5` | — |
| NOT FOR CONSTRUCTION | `#b02418` | 1.4 |

Add one color per additional service (cooling water, nitrogen, product) and put each in the legend. Balloons and valves get white fill so process lines do not show through them — that is the `pid-bg` class the symbols carry, and it is why the sheet is light-only.

### What this skill does not do

It draws conceptual P&IDs. It is not a substitute for an issued-for-design P&ID, does not size equipment or relief devices, and does not perform hazard analysis. Say so if the user's framing suggests they expect otherwise.
