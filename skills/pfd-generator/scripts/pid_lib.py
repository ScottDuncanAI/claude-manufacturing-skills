# -*- coding: utf-8 -*-
"""
pid_lib - primitives for hand-authored P&ID SVGs.

Usage:
    from pid_lib import PID
    d = PID(1400, 940)
    d.title("TK-101 HEATED STIRRED TANK", "Hold stage | Cascade temperature control")
    v = d.vessel(560, 300, 800, 640, level=385)
    d.pipe(f"M 60,500 L {v['side-upper'][0]},{v['side-upper'][1]}", d.RUST)
    d.bubble(140, 500, "PI", "201")
    d.cvalve(300, 500, "TV-101", fail="FC")
    d.sig("M 390,478 L 390,360 L 350,360 L 350,316")
    d.legend([("Process liquid", d.BLUE, False), ("Steam", d.RUST, False),
              ("DCS signal", d.SIG, True)])
    d.save("out.svg")

Symbol geometry lives in assets/symbols/ and is loaded by symbols.py. Nothing in
this module hand-draws a symbol shape. The methods below are thin wrappers that
place a symbol and add its tag text; d.symbol() reaches the other 40-odd directly.

Every equipment and valve method RETURNS its anchors in sheet coordinates:

    v = d.vessel(560, 300, 800, 640)
    d.pipe(f"M 200,400 L {v['side-upper'][0]},{v['side-upper'][1]}")

Route pipes from those anchors rather than re-deriving nozzle positions by hand -
that arithmetic is where nozzles end up floating off the shell.

All coordinates are absolute in viewBox units. Draw order:
equipment -> external pipes -> equipment details -> balloons and valves last
(their white fill hides pipes behind tags).
"""

import os
import sys

try:
    import symbols
except ImportError:  # running from another directory
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import symbols

BLUE = "#1d4e89"   # process liquid
RUST = "#a34a28"   # steam / condensate
CYAN = "#2a7f8f"   # cooling water
GREEN = "#3f7a4d"  # gas / nitrogen
SIG = "#50565f"    # instrument signal
EQ = "#343a46"     # equipment outline
INK = "#111418"
SUB = "#5a6472"
HAIR = "#b8bec7"
LIQ = "#dce8f5"
SHELL = "#f7f8fa"
RED = "#b02418"
FONTS = "'Helvetica Neue', Helvetica, Arial, sans-serif"

# The sheet supplies these once for every symbol on it; symbols.py strips the
# copy each symbol file carries for standalone preview. Light only - the drawing
# relies on opaque white fills to hide what passes behind a symbol, and that
# trick inverts under a dark background.
SHEET_STYLE = ("<style>"
               ".pid-bg{fill:#ffffff}"
               ".pid-fill{fill:#f7f8fa}"
               ".pid-aid{opacity:.7}"
               ".pid-flange{stroke:currentColor}"
               "</style>")


JUMP_R = 12          # radius of a line-jump hop

# Every impulse lead on a sheet is the same length, measured from the surface it
# taps to the edge of the balloon. Leads of assorted lengths read as sloppy even
# when each one is individually fine, and a diagonal lead reads as a mistake.
LEAD_LEN = 36.0

# Gap from the edge of an equipment body to its tag block. One value everywhere,
# so tags sit at a consistent distance instead of wherever they last fitted.
TAG_OFFSET = 16.0

# An arrowhead must be the colour of its own line. Routed lines used to take the
# default blue marker, which puts a blue arrow on the end of a green vapour line.
_MARKER_FOR = {BLUE: "aBlue", RUST: "aRust", CYAN: "aCyan", GREEN: "aGreen",
               SIG: "aSig"}

_DIRVEC = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}


def _step(p, direction, n):
    dx, dy = _DIRVEC.get(direction, (1, 0))
    return (p[0] + dx * n, p[1] + dy * n)


def _push(pts, target, horiz):
    """Append `target`, inserting one corner if the move is diagonal.

    Continues along the axis it is already travelling before turning, which
    keeps the corner away from the nozzle the line just left.
    """
    x0, y0 = pts[-1]
    x1, y1 = target
    if abs(x0 - x1) > 1e-6 and abs(y0 - y1) > 1e-6:
        pts.append((x1, y0) if horiz else (x0, y1))
    pts.append((x1, y1))
    if abs(pts[-1][0] - pts[-2][0]) > 1e-6:
        return True
    if abs(pts[-1][1] - pts[-2][1]) > 1e-6:
        return False
    return horiz


def _dedupe(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    return _simplify(out)


def _simplify(pts):
    """Drop a waypoint that sits on the straight line between its neighbours.

    Only when it lies *between* them - a point beyond both is a genuine
    reversal, which happens when a line has to leave a downward-facing nozzle
    and then climb. That is a real routing problem for the caller to solve with
    a via band, not something to quietly straighten out.
    """
    out = list(pts)
    i = 1
    while i < len(out) - 1:
        (x0, y0), (x1, y1), (x2, y2) = out[i - 1], out[i], out[i + 1]
        collinear_x = abs(x0 - x1) < 1e-6 and abs(x1 - x2) < 1e-6
        collinear_y = abs(y0 - y1) < 1e-6 and abs(y1 - y2) < 1e-6
        between = (min(y0, y2) <= y1 <= max(y0, y2)) if collinear_x else \
                  (min(x0, x2) <= x1 <= max(x0, x2))
        if (collinear_x or collinear_y) and between:
            out.pop(i)
        else:
            i += 1
    return out


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def text_width(s, size, bold=False):
    """Rough width estimate. Verify by rendering; this only catches gross errors."""
    return len(s) * size * (0.60 if bold else 0.55)


class PID:
    BLUE, RUST, CYAN, GREEN, SIG, EQ = BLUE, RUST, CYAN, GREEN, SIG, EQ
    INK, SUB, LIQ, SHELL, RED = INK, SUB, LIQ, SHELL, RED

    def __init__(self, w=1400, h=940, border=True):
        self.w, self.h = w, h
        self.o = []
        # Symbols are emitted into a reserved slot and rendered at save() time,
        # once it is known which of their nozzles anything actually connects to.
        self._placed = []
        self.o.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="{FONTS}">')
        self.o.append(SHEET_STYLE)
        self.o.append('<defs>')
        for name, col in (("aBlue", BLUE), ("aRust", RUST), ("aSig", SIG),
                          ("aCyan", CYAN), ("aGreen", GREEN)):
            self.o.append(
                f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" '
                f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                f'<path d="M 0,0 L 10,5 L 0,10 z" fill="{col}"/></marker>')
        self.o.append('</defs>')
        self.o.append(f'<rect width="{w}" height="{h}" fill="#ffffff"/>')
        if border:
            self.o.append(f'<rect x="20" y="20" width="{w-40}" height="{h-40}" '
                          f'fill="none" stroke="{HAIR}" stroke-width="1"/>')

    def add(self, s):
        self.o.append(s)

    # ---------------------------------------------------------------- symbols
    def symbol(self, symbol_id, at=None, box=None, anchor=None, anchor_at=None,
               scale=1.0, rotate=0.0, about=None, mirror=None, gid=None):
        """Place any symbol from the library. Returns its sheet-space anchors.

        Three ways to position it, in order of usefulness:
          box=(x0, y0, x1, y1)          fit it into a region, aspect preserved
          anchor="inlet", anchor_at=p   land that anchor exactly on sheet point p
          at=(x, y)                     put the symbol origin there

        `anchor` is the one to reach for when a symbol hangs off something else -
        a relief valve on a vessel nozzle, a pump on its suction line - because it
        removes the offset arithmetic that puts nozzles in the wrong place.

        mirror='h' or 'v' flips the symbol about the centre of where it lands, and
        flips the returned anchors with it. Use it to face a symbol's nozzles the
        other way - a column whose reboiler return should be on the left, an
        exchanger whose channel head should face the sheet edge.

        Run `python symbols.py` for every id, or read references/symbol-index.md.
        """
        fitted = ""
        if box is not None:
            at, scale = symbols.fit(symbol_id, box)
            # Recorded so check_layout.py can report how much of the box the
            # fixed-aspect symbol failed to fill.
            fitted = 'data-fit-box="%g,%g,%g,%g"' % tuple(box)
        elif anchor is not None:
            if anchor_at is None:
                raise ValueError("symbol(anchor=...) also needs anchor_at=(x, y)")
            ax, ay = symbols.anchor(symbol_id, anchor)
            at = (anchor_at[0] - ax * scale, anchor_at[1] - ay * scale)
        elif at is None:
            raise ValueError("symbol() needs box=, anchor= with anchor_at=, or at=")
        if mirror not in (None, "h", "v"):
            raise ValueError("mirror must be 'h', 'v', or None")

        w, h = symbols.size(symbol_id)
        anc = symbols.sheet_anchors(symbol_id, at=at, scale=scale)
        sh = symbols.shell(symbol_id, at=at, scale=scale)
        axis_x = at[0] + w * scale / 2.0
        axis_y = at[1] + h * scale / 2.0

        if mirror == "h":
            anc = symbols.flip_anchors_x(anc, axis_x)
            if sh:
                sh = (2 * axis_x - sh[2], sh[1], 2 * axis_x - sh[0], sh[3])
        elif mirror == "v":
            anc = symbols.flip_anchors(anc, axis_y)
            if sh:
                sh = (sh[0], 2 * axis_y - sh[3], sh[2], 2 * axis_y - sh[1])

        if sh:
            # The straight wall, for leads and level lines. Not a port, so it is
            # keyed apart from the nozzles. Also published on the group so the
            # checker can test labels against the visible body rather than the
            # frame, which carries empty margin a label may legitimately sit in.
            anc["shell"] = sh
            fitted += (" " if fitted else "") + \
                'data-shell-box="%g,%g,%g,%g"' % tuple(sh)

        slot = len(self.o)
        self.o.append("")            # filled in by _render_placed() at save time
        self._placed.append({
            "slot": slot, "id": symbol_id, "at": at, "scale": scale,
            "rotate": rotate, "about": about, "gid": gid, "extra": fitted,
            "mirror": mirror, "axis_x": axis_x, "axis_y": axis_y,
            "ports": {k: v for k, v in anc.items() if k != "shell"},
            "used": set(),
        })
        return anc

    # ------------------------------------------------------------ connections
    def _touch(self, *points):
        """Mark any nozzle a line actually lands on, so it survives pruning."""
        for pt in points:
            if pt is None:
                continue
            for p in self._placed:
                for name, port in p["ports"].items():
                    if abs(port[0] - pt[0]) < 1.5 and abs(port[1] - pt[1]) < 1.5:
                        p["used"].add(name)

    def _render_placed(self):
        """Draw each symbol with only the nozzles something connects to.

        A stem is structural rather than a process connection, so it is always
        kept; an actuator would otherwise lose the stub joining it to its body.
        Everything else is drawn only if a line lands on it.
        """
        for p in self._placed:
            keep = set(p["used"]) | {"stem"}
            markup = symbols.place(
                p["id"], at=p["at"], scale=p["scale"], rotate=p["rotate"],
                about=p["about"], gid=p["gid"], extra=p["extra"],
                keep_nozzles=keep)
            if p["mirror"] == "h":
                markup = symbols.flip_horizontal(markup, p["axis_x"])
            elif p["mirror"] == "v":
                markup = symbols.flip_vertical(markup, p["axis_y"])
            self.o[p["slot"]] = markup

    # ---------------------------------------------------------------- text
    def txt(self, x, y, s, size=10, fill=INK, weight="normal",
            anchor="start", ls=0, inside=False, owner=None):
        """inside=True marks text that belongs on top of a symbol - an instrument
        tag in its balloon, a level label in its vessel - so check_layout.py does
        not report it as a collision.

        owner=(x0, y0, x1, y1) is the box of the symbol this text names, so the
        checker can report a tag that has drifted away from its own equipment.
        """
        extra = f' letter-spacing="{ls}"' if ls else ""
        if inside:
            extra += ' data-inside="1"'
        if owner:
            extra += ' data-owner="%g,%g,%g,%g"' % tuple(owner)
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{fill}" text-anchor="{anchor}"{extra}>{s}</text>')

    def title(self, main, subtitle=None, stamp=True):
        self.txt(45, 60, esc(main), size=21, weight="bold")
        if subtitle:
            self.txt(45, 82, esc(subtitle), size=11.5, fill=SUB)
        if stamp:
            x = self.w - 222
            self.add(f'<rect x="{x}" y="42" width="177" height="24" fill="none" '
                     f'stroke="{RED}" stroke-width="1.4"/>')
            self.txt(x + 88, 59, "NOT FOR CONSTRUCTION", size=11, weight="bold",
                     fill=RED, anchor="middle", ls=0.4)

    # ---------------------------------------------------------------- lines
    def pipe(self, d, color=BLUE, arrow=False, width=2.4, internal=False):
        """Raw path. `internal=True` marks a coil, sparger or dip pipe drawn
        inside a vessel, so the checker does not report it for running through
        the equipment it is inside - which is the whole point of an internal."""
        key = _MARKER_FOR.get(color, "aBlue")
        m = f' marker-end="url(#{key})"' if arrow else ''
        tag = ' data-internal="1"' if internal else ''
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" '
                 f'stroke-linejoin="round"{m}{tag}/>')

    def sig(self, d, arrow=True):
        """Instrument signal from a raw path. Arrow points INTO the receiving device.

        Prefer loop() - it lands the arrowhead on the receiving device's declared
        signal anchor instead of a coordinate you worked out by eye.
        """
        m = ' marker-end="url(#aSig)"' if arrow else ''
        self.add(f'<path d="{d}" fill="none" stroke="{SIG}" stroke-width="1.35" '
                 f'stroke-dasharray="7,5.5"{m}/>')

    # ---------------------------------------------------------------- routing
    @staticmethod
    def port(x, y, direction="right", name=""):
        """A connection point that is not on a symbol - a tee, or a header stub.

        `direction` is the way the line leaves it, so route() treats it exactly
        like a nozzle.
        """
        return symbols.Port(x, y, direction, name)

    @staticmethod
    def edge_port(x, y, direction="left", name="edge"):
        """Where a line runs off the sheet to somewhere else.

        Every one of these needs a destination label beside it - check_layout.py
        reports an unlabelled boundary stub, because a line that leaves the sheet
        without saying where it goes is not a drawing anyone can use.
        """
        return symbols.Port(x, y, direction, name)

    def route(self, a, b, color=BLUE, arrow=True, width=2.4, via=(), stub=24,
              jumps=()):
        """Orthogonal pipe from port `a` to port `b`. Returns the waypoints.

        The path leaves `a` along the way its nozzle faces and enters `b` along
        the way *its* nozzle faces, so both ends land exactly on the connection
        and approach it from outside the equipment. Routing to a nozzle by hand
        is how a line ends up crossing the body it was meant to connect to, or
        stopping one band short of the nozzle centre.

            d.route(pump['discharge'], col['reflux'], via=[(None, 180)])

        via  - waypoints as (x, y); either may be None meaning "keep the current
               value". This is how you pin a run to a planned band or corridor.
        stub - how far the line runs straight out of each nozzle before it may
               turn. Keeps the corner off the equipment.
        jumps- (x, y) points where a horizontal run should hop a line it crosses.
               The hop and the break in the path are emitted together, so the
               path cannot be left unbroken under the arc.
        """
        pts = self._route_points(a, b, via, stub)
        marker = _MARKER_FOR.get(color, "aBlue")
        self.add(self._ortho_path(pts, color, width, arrow, jumps, marker=marker))
        self._touch(pts[0], pts[-1])
        return pts

    @staticmethod
    def _route_points(a, b, via=(), stub=24):
        ax, ay = float(a[0]), float(a[1])
        bx, by = float(b[0]), float(b[1])
        ad = getattr(a, "dir", "right")
        bd = getattr(b, "dir", "left")

        pts = [(ax, ay)]
        horiz = ad in ("left", "right")
        if stub:
            pts.append(_step((ax, ay), ad, stub))

        for w in via:
            wx = pts[-1][0] if w[0] is None else float(w[0])
            wy = pts[-1][1] if w[1] is None else float(w[1])
            horiz = _push(pts, (wx, wy), horiz)
            # A via that pins only y is an elevation band, so the next leg must
            # travel ALONG it; one that pins only x is a corridor, so the next
            # leg runs down it. Without this the line reaches the band and then
            # immediately leaves it at the stub elevation, which puts the run
            # somewhere nobody planned.
            if w[0] is None and w[1] is not None:
                horiz = True
            elif w[1] is None and w[0] is not None:
                horiz = False

        # Enter b's stub point, then run straight down the nozzle axis into b.
        if stub:
            horiz = _push(pts, _step((bx, by), bd, stub), horiz)
        _push(pts, (bx, by), horiz)
        return _dedupe(pts)

    @staticmethod
    def _ortho_path(pts, color, width, arrow, jumps=(), dashed=False,
                    marker="aBlue"):
        d = f"M {pts[0][0]:g},{pts[0][1]:g}"
        for i in range(1, len(pts)):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            hops = []
            if abs(y1 - y0) < 1e-6:                     # horizontal segment
                for jx, jy in jumps:
                    if abs(jy - y0) < 1.0 and min(x0, x1) < jx < max(x0, x1):
                        hops.append(jx)
                hops.sort(reverse=x1 < x0)
            s = 1 if x1 > x0 else -1
            for jx in hops:
                d += f" L {jx - s*JUMP_R:g},{y0:g}"
                d += (f" A {JUMP_R} {JUMP_R} 0 0 {1 if s > 0 else 0} "
                      f"{jx + s*JUMP_R:g},{y0:g}")
            d += f" L {x1:g},{y1:g}"
        dash = ' stroke-dasharray="7,5.5"' if dashed else ''
        m = f' marker-end="url(#{marker})"' if arrow else ''
        return (f'<path d="{d}" fill="none" stroke="{color}" '
                f'stroke-width="{width}" stroke-linejoin="round"{dash}{m}/>')

    def loop(self, a, b, via=(), stub=20, arrow=True):
        """Dashed instrument signal from port `a` to port `b`. Returns waypoints.

        `b` is normally a valve's `signal` port, which cvalve() and manual_valve()
        return. Using it means the arrowhead lands on the actuator instead of near
        it - an output arrow that stops short of its valve is the defect a
        reviewer notices first.
        """
        pts = self._route_points(a, b, via, stub)
        self.add(self._ortho_path(pts, SIG, 1.35, arrow, dashed=True,
                                  marker="aSig"))
        self._touch(pts[0], pts[-1])
        return pts

    def lead(self, a, b, c=None, dd=None, y=None):
        """Impulse connection from equipment to a balloon. Both ends must touch.

        Legacy form `lead(x1, y1, x2, y2)` still works for a connection whose
        endpoints you genuinely want to state outright.

        Accepts ports, balloon port dicts, or raw (x, y) pairs, and picks the
        balloon port nearest the other end so the line lands on the circle rather
        than near it:

            d.lead(v['shell'], lt202, y=470)   # wall of v at elevation 470
            d.lead(pump['discharge'], fi101)

        Passing a shell box with `y` taps the straight wall at that elevation.
        Aiming a lead at the symbol's frame instead of its shell is what leaves a
        transmitter floating clear of the vessel - a column's frame can be 50
        units outside its actual wall.
        """
        if isinstance(c, (int, float)) and isinstance(dd, (int, float)):
            p, q = (a, b), (c, dd)
        else:
            y = c if isinstance(c, (int, float)) and y is None else y
            p = self._lead_end(a, b, y)
            q = self._lead_end(b, a, y)
        self.add(f'<line x1="{p[0]:g}" y1="{p[1]:g}" x2="{q[0]:g}" y2="{q[1]:g}" '
                 f'stroke="{EQ}" stroke-width="1.2"/>')
        self._touch(p, q)
        return p, q

    @staticmethod
    def _lead_end(a, other, y=None):
        """Resolve one end of a lead to a concrete point that sits on the thing."""
        # A shell box (x0, y0, x1, y1): tap the wall nearest `other`.
        if isinstance(a, (tuple, list)) and len(a) == 4 and not hasattr(a, "dir"):
            x0, y0, x1, y1 = a
            ref = PID._point_of(other)
            oy = y if y is not None else ref[1]
            oy = min(max(oy, y0), y1)
            # Tap the wall the balloon is actually on. Defaulting to the left
            # wall sends the lead straight across the equipment to reach a
            # balloon sitting on its right.
            return (x0 if abs(ref[0] - x0) <= abs(ref[0] - x1) else x1, oy)
        # A balloon: choose the port facing `other`.
        if isinstance(a, dict):
            ref = PID._point_of(other)
            named = {k: v for k, v in a.items()
                     if k in ("top", "bottom", "left", "right")}
            if named:
                return min(named.values(),
                           key=lambda p: (p[0] - ref[0]) ** 2 + (p[1] - ref[1]) ** 2)
            return a.get("center", next(iter(a.values())))
        return (a[0], a[1])

    @staticmethod
    def _point_of(x):
        if isinstance(x, dict):
            c = x.get("center")
            if c is not None:
                return (c[0], c[1])
            vals = list(x.values())
            return (sum(v[0] for v in vals) / len(vals),
                    sum(v[1] for v in vals) / len(vals))
        if isinstance(x, (tuple, list)) and len(x) == 4 and not hasattr(x, "dir"):
            return ((x[0] + x[2]) / 2, (x[1] + x[3]) / 2)
        return (x[0], x[1])

    def line_jump(self, x, y, color=BLUE, r=14):
        """Semicircular hop. Break the underlying pipe path either side of x."""
        self.add(f'<path d="M {x-r},{y} A {r} {r} 0 0 1 {x+r},{y}" fill="none" '
                 f'stroke="{color}" stroke-width="2.4"/>')

    # ---------------------------------------------------------------- instruments
    #: balloon circle radius in symbol units, used to turn the caller's r= into a
    #: scale factor. The centre comes from each symbol's own "center" anchor, not
    #: a constant - the PLC diamond sits in a wider frame than the round balloons.
    _BUBBLE_R = 14.0

    def bubble(self, cx, cy, top, bot, shared=False, panel=False, plc=False, r=22):
        """Instrument balloon centred on (cx, cy). Returns its sheet anchors.

        shared=True -> DCS shared display (circle in square)
        panel=True  -> panel mounted (chord line)
        plc=True    -> logic solver (diamond in square)
        The tag is drawn here, not baked into the symbol, so it stays editable.
        """
        which = ("bubble-plc" if plc else
                 "bubble-dcs" if shared else
                 "bubble-panel" if panel else "bubble-field")
        sid = f"instruments/{which}"
        s = r / self._BUBBLE_R
        ax, ay = symbols.anchor(sid, "center")
        at = (cx - ax * s, cy - ay * s)
        self.add(symbols.place(sid, at=at, scale=s))
        self.txt(cx, cy - 2, esc(top), size=11.5, weight="bold", anchor="middle",
                 inside=True)
        self.txt(cx, cy + 12, esc(bot), size=10, anchor="middle", inside=True)
        return symbols.sheet_anchors(sid, at=at, scale=s)

    def tap(self, at, direction, top, bot, r=22, dist=LEAD_LEN, **kw):
        """Transmitter or gauge tapped off a pipe or a vessel wall.

            d.tap((760, 178), 'down', 'FT', '203')
            d.tap(drum['shell'], 'left', 'LT', '202', y=500)

        Places the balloon at the standard distance from the tap and draws the
        lead between them. The lead is therefore always straight, always along
        one axis, and always the same length - which is what a transmitter looks
        like on a real sheet. Positioning the balloon first and then drawing a
        line to it is how leads end up diagonal and of assorted lengths.

        `at` may be a point, a port, or a shell box; with a shell box pass `y=`
        (or `x=` for a top or bottom tap) to say where on the wall to tap.
        """
        pt = self._tap_point(at, direction, kw.pop("x", None), kw.pop("y", None))
        dx, dy = _DIRVEC[direction]
        edge = (pt[0] + dx * dist, pt[1] + dy * dist)
        ctr = (edge[0] + dx * r, edge[1] + dy * r)
        b = self.bubble(ctr[0], ctr[1], top, bot, r=r, **kw)
        self.add(f'<line x1="{pt[0]:g}" y1="{pt[1]:g}" x2="{edge[0]:g}" '
                 f'y2="{edge[1]:g}" stroke="{EQ}" stroke-width="1.2"/>')
        return b

    @staticmethod
    def _tap_point(at, direction, x=None, y=None):
        """Where the lead leaves. On a shell box, the wall the balloon is on."""
        if isinstance(at, (tuple, list)) and len(at) == 4 and not hasattr(at, "dir"):
            x0, y0, x1, y1 = at
            if direction == "left":
                return (x0, min(max(y if y is not None else (y0 + y1) / 2, y0), y1))
            if direction == "right":
                return (x1, min(max(y if y is not None else (y0 + y1) / 2, y0), y1))
            if direction == "up":
                return (min(max(x if x is not None else (x0 + x1) / 2, x0), x1), y0)
            return (min(max(x if x is not None else (x0 + x1) / 2, x0), x1), y1)
        return (at[0], at[1])

    # valve frame: process line at y=32, faces at x=4 and x=44, stem at (24, 20)
    _VALVE_C = (24.0, 32.0)

    #: half-height of a valve bowtie in symbol units (spans y 21..43 about 32)
    _VALVE_HALF = 11.0

    def cvalve(self, cx, cy, tag, fail=None, actuator="below", tag_dy=None,
               tag_dx=0, body="valves/bodies/globe",
               act="valves/actuators/diaphragm", scale=1.0, gid=None):
        """Control valve centred on (cx, cy). Returns its sheet anchors.

        actuator='above' or 'below' - put it on the side the signal arrives from,
        so the signal never crosses the process line. body= and act= reach the
        rest of the library: a large MOV is body='valves/bodies/butterfly',
        act='valves/actuators/motor'.

        The tag places itself TAG_OFFSET from the valve body, on the side the
        actuator is *not* on, so it sits close without landing on the actuator or
        its signal. Nudge it along the line with `tag_dx` if something is in the
        way; `tag_dy` overrides the distance outright and is a last resort - a
        valve tag that has drifted is as unreadable as an equipment tag that has.
        """
        vx, vy = self._VALVE_C
        at = (cx - vx * scale, cy - vy * scale)
        inner = symbols.compose(body, act, at=at, scale=scale, gid=gid)
        anc = symbols.sheet_anchors(body, at=at, scale=scale)
        anc.update(self._actuator_ports(body, act, at, scale))
        if actuator == "below":
            inner = symbols.flip_vertical(inner, cy)
            anc = symbols.flip_anchors(anc, cy)
        self.add(inner)
        label = f"{esc(tag)}  ({esc(fail)})" if fail else esc(tag)
        if tag_dy is None:
            edge = self._VALVE_HALF * scale + TAG_OFFSET
            # Opposite the actuator: that side carries the stem and the signal.
            tag_dy = -edge if actuator == "below" else edge + 8.0
        # tag_dx steps the tag off the actuator's own signal corridor - the
        # signal runs straight up or down from the actuator, so a tag centred
        # on the valve lands on its own control line.
        half = 24 * scale
        self.txt(cx + tag_dx, cy + tag_dy, label, size=10.5, weight="bold",
                 anchor="middle",
                 owner=(cx - half, cy - half, cx + half, cy + half))
        return anc

    @staticmethod
    def _actuator_ports(body, act, at, scale):
        """The actuator's own anchors, in sheet coordinates.

        compose() overlays the actuator on the body by matching stem anchors, so
        the actuator's signal point has to be shifted by the same delta. Without
        this the caller has nothing to aim a controller output at and ends up
        estimating it - which is why every signal arrow on the first C-201 sheet
        stopped short of its valve.
        """
        bsx, bsy = symbols.anchor(body, "stem")
        asx, asy = symbols.anchor(act, "stem")
        dx, dy = bsx - asx, bsy - asy
        out = {}
        for name, (x, y) in symbols.anchors(act).items():
            if name == "stem":
                continue
            out[name] = symbols.Port(at[0] + (x + dx) * scale,
                                     at[1] + (y + dy) * scale,
                                     symbols.anchor_dir(act, name), name)
        return out

    def manual_valve(self, cx, cy, tag=None, body="valves/bodies/gate",
                     act="valves/actuators/handwheel", actuator="above",
                     scale=1.0, tag_dy=None, tag_dx=0, gid=None):
        """Hand valve centred on (cx, cy). Returns its sheet anchors.

        Defaults to a gate valve with a handwheel - the ordinary block valve. Use
        body='valves/bodies/ball', act='valves/actuators/lever' for a quarter turn.
        """
        vx, vy = self._VALVE_C
        at = (cx - vx * scale, cy - vy * scale)
        inner = symbols.compose(body, act, at=at, scale=scale, gid=gid)
        anc = symbols.sheet_anchors(body, at=at, scale=scale)
        anc.update(self._actuator_ports(body, act, at, scale))
        if actuator == "below":
            inner = symbols.flip_vertical(inner, cy)
            anc = symbols.flip_anchors(anc, cy)
        self.add(inner)
        if tag:
            if tag_dy is None:
                edge = self._VALVE_HALF * scale + TAG_OFFSET
                tag_dy = -edge if actuator == "below" else edge + 8.0
            half = 24 * scale
            self.txt(cx + tag_dx, cy + tag_dy, esc(tag), size=10, weight="bold",
                     anchor="middle",
                     owner=(cx - half, cy - half, cx + half, cy + half))
        return anc

    def inline(self, symbol_id, cx, cy, tag=None, scale=1.0, rotate=0.0,
               tag_dy=None, tag_dx=0, gid=None):
        """Any in-line item whose process line runs across its frame at y=32:
        check valves, reducers, strainers, orifice plates, blinds, restriction
        orifices, rupture discs. Centres it on (cx, cy) and returns sheet anchors.

        Not for a relief valve or a rotameter - those are vertical devices whose
        inlet is on an end, not a side. Place those with
        symbol(anchor='inlet', anchor_at=(x, y)) so the inlet lands on the nozzle.
        """
        w, h = symbols.size(symbol_id)
        at = (cx - (w / 2.0) * scale, cy - 32.0 * scale)
        self.add(symbols.place(symbol_id, at=at, scale=scale, rotate=rotate,
                               about=(w / 2.0, 32.0), gid=gid))
        if tag:
            if tag_dy is None:
                tag_dy = self._VALVE_HALF * scale + TAG_OFFSET + 8.0
            hw, hh = w * scale / 2.0, 24 * scale
            self.txt(cx + tag_dx, cy + tag_dy, esc(tag), size=10, weight="bold",
                     anchor="middle",
                     owner=(cx - hw, cy - hh, cx + hw, cy + hh))
        return symbols.sheet_anchors(symbol_id, at=at, scale=scale)

    # ---------------------------------------------------------------- equipment
    def vessel(self, x0, y0, x1, y1, r=26, level=None, level_label=None,
               symbol="equipment/vessel-vertical", gid=None):
        """Fit a vessel symbol into the box (x0, y0, x1, y1). Returns sheet anchors.

        Aspect ratio is preserved, so ask for a box roughly the shape of the symbol
        or it will sit centred with slack around it - run check_layout.py, which
        reports that slack. `level` is a sheet y value; the liquid tint is clipped
        to the straight shell, never to head curvature. `r` is accepted and ignored
        (the symbol carries its own head geometry).

        symbol= reaches the rest of the library: 'equipment/vessel-horizontal',
        'equipment/tank-agitated', 'equipment/column-trayed', and so on.
        """
        at, s = symbols.fit(symbol, (x0, y0, x1, y1))
        self.add(symbols.place(symbol, at=at, scale=s, gid=gid,
                               extra='data-fit-box="%g,%g,%g,%g"' % (x0, y0, x1, y1)))
        if level is not None:
            sh = symbols.shell(symbol, at=at, scale=s)
            if sh is not None:
                sx0, sy0, sx1, sy1 = sh
                top = min(max(level, sy0), sy1)
                if top < sy1:
                    self.add(f'<rect x="{sx0+1.5:g}" y="{top:g}" '
                             f'width="{sx1-sx0-3:g}" height="{sy1-top:g}" '
                             f'fill="{LIQ}" opacity="0.72"/>')
                    self.add(f'<line x1="{sx0+5:g}" y1="{top:g}" x2="{sx1-5:g}" '
                             f'y2="{top:g}" stroke="{BLUE}" stroke-width="1.2" '
                             f'stroke-dasharray="7,5"/>')
                    if level_label:
                        self.txt(sx1 - 8, top - 8, esc(level_label), size=8.5,
                                 fill=SUB, anchor="end", ls=0.3, inside=True)
        anc = symbols.sheet_anchors(symbol, at=at, scale=s)
        sh = symbols.shell(symbol, at=at, scale=s)
        if sh:
            anc["shell"] = sh
        return anc

    def pump(self, cx, cy, tag=None, symbol="equipment/pump-centrifugal",
             scale=1.0, tag_dy=None, mirror=None, gid=None):
        """Pump with its suction anchor at (cx, cy). Returns sheet anchors.

        The suction faces left by default. **Mirror the pump so its suction
        faces the source it draws from.** Feeding a left-facing suction from a
        drum on the right forces the line to wrap around the pump and arrive on
        the far side, which reads as an arrow pointing away from the machine.
        """
        av = symbols.anchors(symbol)
        sx, sy = av.get("suction", av.get("inlet", (4.0, 34.0)))
        w, h = symbols.size(symbol)
        if mirror == "h":
            sx = w - sx
        at = (cx - sx * scale, cy - sy * scale)
        anc = self.symbol(symbol, at=at, scale=scale, mirror=mirror, gid=gid)
        if tag:
            dy = tag_dy if tag_dy is not None else (h - sy) * scale + 20
            self.txt(cx + (w / 2.0 - sx) * scale, cy + dy, esc(tag),
                     size=11, weight="bold", anchor="middle",
                     owner=self._box_of(anc))
        return anc

    def agitator(self, cx, top, shaft_bottom, tag="AG-101"):
        """Motor, shaft and turbine sized to the vessel it sits in.

        Parametric on purpose: the shaft length depends on the vessel, so there is
        no fixed-aspect symbol that fits. For a tank whose agitator is part of the
        equipment, use vessel(symbol='equipment/tank-agitated') instead and do not
        call this.
        """
        self.add(f'<rect x="{cx-28}" y="{top-44}" width="56" height="44" '
                 f'fill="#ffffff" stroke="{EQ}" stroke-width="1.6"/>')
        self.txt(cx, top - 15, "M", size=15, weight="bold", anchor="middle")
        self.add(f'<line x1="{cx}" y1="{top}" x2="{cx}" y2="{shaft_bottom}" '
                 f'stroke="{EQ}" stroke-width="2"/>')
        b = shaft_bottom
        self.add(f'<path d="M {cx-32},{b+4} L {cx-4},{b-14} L {cx-4},{b-5} '
                 f'L {cx-32},{b+13} Z" fill="{EQ}"/>')
        self.add(f'<path d="M {cx+32},{b+4} L {cx+4},{b-14} L {cx+4},{b-5} '
                 f'L {cx+32},{b+13} Z" fill="{EQ}"/>')
        self.txt(cx + 42, top - 18, esc(tag), size=10.5, weight="bold")

    def steam_trap(self, cx, cy, tag="ST-101", size=28, tag_dx=0, gid=None):
        """Steam trap centred on (cx, cy) in a vertical drop. Returns sheet anchors."""
        sid = "fittings/steam-trap"
        s = size / 28.0
        at = (cx - 22.0 * s, cy - 24.0 * s)
        self.add(symbols.place(sid, at=at, scale=s, gid=gid))
        if tag:
            # 10 units from the trap centre to the bottom of its box, then the
            # same standard gap every other tag on the sheet uses.
            hw, hh = 22 * s, 10 * s
            self.txt(cx + tag_dx, cy + hh + TAG_OFFSET + 8.0, esc(tag), size=10,
                     weight="bold", anchor="middle",
                     owner=(cx - hw, cy - hh, cx + hw, cy + hh))
        return symbols.sheet_anchors(sid, at=at, scale=s)

    def equip_tag(self, *args, service=None, detail=None, of=None, side="below",
                  along=0.0):
        """Equipment identification, placed a standard distance from the body.

            d.equip_tag("V-201", service="REFLUX DRUM", of=drum)          # auto
            d.equip_tag("V-201", of=drum, side="left")                    # pick a side
            d.equip_tag(1240, 610, "V-201", service="REFLUX DRUM", of=drum)  # explicit

        Given `of` and no coordinates, the block sits TAG_OFFSET from the chosen
        edge of the equipment body, centred on it. Hand-placing every tag to dodge
        whatever is nearby is how tags drift until a reader cannot tell what they
        label.

        To clear an obstruction, change `side`, or slide the tag along that edge
        with `along` (+ is right or down). The perpendicular distance stays at
        TAG_OFFSET either way, so every tag on the sheet sits the same distance
        off its equipment.
        """
        if len(args) == 3:
            cx, y, tag = args
        elif len(args) == 1:
            tag = args[0]
            if of is None:
                raise ValueError("equip_tag(tag) needs of=<ports> to place itself")
            cx, y = self._tag_origin(self._box_of(of), side,
                                     1 + bool(service) + bool(detail))
            if side in ("below", "above"):
                cx += along
            else:
                y += along
        else:
            raise TypeError("equip_tag(tag, of=...) or equip_tag(cx, y, tag)")
        own = self._box_of(of) if of else None
        self.txt(cx, y, esc(tag), size=14, weight="bold", anchor="middle", owner=own)
        if service:
            self.txt(cx, y + 18, esc(service), size=10, fill=SUB, anchor="middle",
                     ls=0.4, owner=own)
        if detail:
            self.txt(cx, y + 35, esc(detail), size=9, fill=SUB, anchor="middle",
                     owner=own)

    @staticmethod
    def _tag_origin(body, side, lines):
        """First baseline of a tag block sitting TAG_OFFSET off `body`."""
        x0, y0, x1, y1 = body
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        span = 18.0 * (lines - 1)          # baseline of first line to last
        if side == "below":
            return cx, y1 + TAG_OFFSET + 12.0
        if side == "above":
            return cx, y0 - TAG_OFFSET - span
        if side == "left":
            return x0 - TAG_OFFSET - 60.0, cy - span / 2.0
        if side == "right":
            return x1 + TAG_OFFSET + 60.0, cy - span / 2.0
        raise ValueError("side must be below, above, left, or right")

    @staticmethod
    def _box_of(ports):
        """Bounding box of a ports dict, used to tie a tag to its equipment."""
        sh = ports.get("shell") if isinstance(ports, dict) else None
        if sh:
            return tuple(sh)
        pts = [v for k, v in ports.items() if k != "shell"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    # ---------------------------------------------------------------- sheet furniture
    def notes(self, x, y, heading, bullets, size=9.5):
        self.txt(x, y, esc(heading), size=11, weight="bold", ls=0.4)
        for i, b in enumerate(bullets):
            self.txt(x, y + 24 + i * 18, "&#8226;  " + esc(b), size=size, fill=SUB)

    def design_basis(self, cx, y, text, size=9.5):
        self.txt(cx, y, esc(text), size=size, fill=SUB, anchor="middle")

    def legend(self, entries, y=886, x=60, gap=210, size=12):
        """entries: list of (label, color, dashed)."""
        cx = x
        for label, color, dashed in entries:
            dash = ' stroke-dasharray="7,5.5"' if dashed else ''
            wgt = 1.6 if dashed else 2.8
            self.add(f'<line x1="{cx}" y1="{y}" x2="{cx+45}" y2="{y}" '
                     f'stroke="{color}" stroke-width="{wgt}"{dash}/>')
            self.txt(cx + 55, y + 5, esc(label), size=size, fill=SUB)
            cx += max(gap, 55 + text_width(label, size) + 40)

    def revision(self, text, y=890):
        self.txt(self.w - 55, y, esc(text), size=9, fill=SUB, anchor="end")

    # ---------------------------------------------------------------- output
    def save(self, path):
        self._render_placed()
        out = "\n".join(self.o + ["</svg>"])
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(out)
        return path


# ------------------------------------------------------------------ rendering
def _chrome():
    """First Chrome or Edge on this machine, or None."""
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    candidates = [
        os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def render(svg_path, png_path, width=1680):
    """Rasterise for the look-at-it step. Tries each renderer that is installed.

    cairosvg is the most faithful but needs native Cairo, which pip does not supply
    on Windows. Headless Chrome is the best fallback there: it is a real browser
    engine, so it honours markers and CSS classes. svglib is last because it drops
    <marker> arrowheads silently, which hides exactly the defect you are looking for.
    """
    tried = []

    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=png_path, output_width=width)
        return png_path
    except Exception as e:  # not installed, or no native Cairo
        tried.append(f"cairosvg: {e}")

    exe = _chrome()
    if exe:
        import re
        import subprocess
        import pathlib
        src = open(svg_path, encoding="utf-8").read(400)
        m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', src)
        vw, vh = (float(m.group(1)), float(m.group(2))) if m else (width, width * 0.7)
        uri = pathlib.Path(os.path.abspath(svg_path)).as_uri()
        # The SVG carries width/height, so a browser draws it at natural size and
        # a larger window just adds white space. Scale with the device pixel
        # ratio instead - otherwise every zoomed crop comes back blank, which is
        # worse than no zoom at all because it looks like a clean drawing.
        ratio = max(0.1, float(width) / vw)
        cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               f"--force-device-scale-factor={ratio:g}",
               f"--screenshot={os.path.abspath(png_path)}",
               f"--window-size={int(round(vw))},{int(round(vh))}", uri]
        try:
            subprocess.run(cmd, capture_output=True, timeout=120)
            if os.path.isfile(png_path):
                return png_path
            tried.append("chrome: produced no file")
        except Exception as e:
            tried.append(f"chrome: {e}")
    else:
        tried.append("chrome: not found")

    try:
        from svglib.svglib import svg2rlg
        from reportlab.graphics import renderPM
        renderPM.drawToFile(svg2rlg(svg_path), png_path, fmt="PNG")
        return png_path
    except Exception as e:
        tried.append(f"svglib: {e}")

    raise RuntimeError(
        "No renderer available. Install one of:\n"
        "  pip install cairosvg      (needs native Cairo; usually fails on Windows)\n"
        "  pip install svglib reportlab   (pure Python; drops arrowheads)\n"
        "or install Chrome or Edge, which this function will find automatically.\n"
        "Tried:\n  " + "\n  ".join(tried))


def zoom(png_path, out_path, box, src_width=3200, canvas_width=1400):
    """box = (x0, y0, x1, y1) in viewBox units. Render at src_width first."""
    from PIL import Image
    im = Image.open(png_path)
    s = src_width / float(canvas_width)
    im.crop(tuple(int(v * s) for v in box)).save(out_path)
    return out_path
