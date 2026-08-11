"""Symbol loader for the PFD generator.

The SVG files under assets/symbols/ are the single source of truth for geometry.
Nothing in this module or in pid_lib.py should ever hand-draw a symbol shape.

Typical use:

    from symbols import place, compose, place_fit

    svg_fragments = [
        place_fit("equipment/vessel-vertical", (560, 300, 800, 700)),
        compose("valves/bodies/globe", "valves/actuators/diaphragm", at=(420, 500)),
    ]

Anchor contract
---------------
Every file declares its connection points as data-anchor-* attributes on the root,
in that file's own coordinate system. Valve bodies and actuators share one 48-wide
frame with the stem anchor at (24, 20), so the default body+actuator composition is
an overlay with zero translation. compose() still does the anchor arithmetic rather
than assuming that, so a future actuator on a different frame still lands correctly.

Sizing contract
---------------
Symbols are fixed aspect ratio. place() scales uniformly. place_fit() fits a symbol
inside a sheet box, centred, preserving aspect - so a box whose shape differs from
the symbol's leaves slack rather than distorting the drawing. Ask for a box close to
the symbol's natural proportions; check_layout.py warns when the slack is large.

Run this file directly to audit the library:

    python symbols.py                 # every id, its anchors, and its viewBox
    python symbols.py --check         # fail loudly on a symbol with no anchors
    python symbols.py --build-manifest
"""

from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from typing import Dict, Tuple

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

_HERE = os.path.dirname(os.path.abspath(__file__))
SYMBOL_ROOT = os.path.normpath(os.path.join(_HERE, "..", "assets", "symbols"))
MANIFEST = os.path.join(SYMBOL_ROOT, "manifest.json")

# Stripped on load. The sheet supplies one <style> block for the whole drawing;
# duplicating it once per symbol is both wasteful and a specificity hazard.
_DROP = {f"{{{SVG_NS}}}title", f"{{{SVG_NS}}}desc", f"{{{SVG_NS}}}style"}

# Presentation attributes hoisted from the symbol root onto its wrapper <g>.
_INHERIT = ("color", "fill", "stroke", "stroke-width", "stroke-linejoin")

_cache: Dict[str, dict] = {}


class SymbolError(KeyError):
    pass


_OPPOSITE = {"left": "right", "right": "left", "up": "down", "down": "up"}


class Port(tuple):
    """A connection point: (x, y) plus the direction the nozzle faces.

    Subclasses tuple so `p[0]`, `p[1]` and `x, y = p` keep working everywhere a
    plain coordinate pair was used before. `.dir` is what the router needs to
    approach a nozzle from the correct side instead of running over the symbol
    and terminating on its far face.
    """

    def __new__(cls, x, y, direction="right", name=""):
        self = super().__new__(cls, (float(x), float(y)))
        self.dir = direction
        self.name = name
        return self

    @property
    def x(self):
        return self[0]

    @property
    def y(self):
        return self[1]

    def flipped_x(self, axis):
        """Mirror about a vertical line. Only left/right swap - a nozzle facing
        up still faces up after the symbol is flipped side to side. Flipping the
        other axis too makes the router stub the wrong way and drive the line
        backwards into the nozzle."""
        d = _OPPOSITE[self.dir] if self.dir in ("left", "right") else self.dir
        return Port(2 * axis - self[0], self[1], d, self.name)

    def flipped_y(self, axis):
        """Mirror about a horizontal line. Only up/down swap."""
        d = _OPPOSITE[self.dir] if self.dir in ("up", "down") else self.dir
        return Port(self[0], 2 * axis - self[1], d, self.name)

    def __repr__(self):
        return f"Port({self[0]:g},{self[1]:g},{self.dir}{',' + self.name if self.name else ''})"


def _path_for(symbol_id: str) -> str:
    p = os.path.join(SYMBOL_ROOT, symbol_id + ".svg")
    if not os.path.isfile(p):
        raise SymbolError(
            f"no symbol {symbol_id!r} (looked for {p}). "
            "Symbol ids are paths relative to assets/symbols, without the .svg."
        )
    return p


def _read(symbol_id: str) -> dict:
    """Parse a symbol file once. Returns inner markup, anchors, and viewBox size."""
    if symbol_id in _cache:
        return _cache[symbol_id]

    root = ET.parse(_path_for(symbol_id)).getroot()

    anchors: Dict[str, Tuple[float, float]] = {}
    dirs: Dict[str, str] = {}
    for key, val in root.attrib.items():
        if key.startswith("data-anchor-dir-"):
            dirs[key[len("data-anchor-dir-"):]] = val.strip()
        elif key.startswith("data-anchor-"):
            try:
                x, y = (float(v) for v in val.split(","))
            except ValueError as e:
                raise SymbolError(
                    f"{symbol_id!r} anchor {key!r} is {val!r}; expected 'x,y'"
                ) from e
            anchors[key[len("data-anchor-"):]] = (x, y)

    vb = root.get("viewBox")
    if not vb:
        raise SymbolError(f"{symbol_id!r} has no viewBox")
    _, _, vw, vh = (float(v) for v in vb.replace(",", " ").split())

    # data-shell="x0,y0,x1,y1" marks the straight shell of a vessel - the only
    # region a liquid level or a nozzle may legitimately land on.
    sh = root.get("data-shell")
    shell_box = tuple(float(v) for v in sh.split(",")) if sh else None

    inherited = {k: root.get(k) for k in _INHERIT if root.get(k) is not None}

    parts = []
    for child in root:
        if child.tag in _DROP:
            continue
        parts.append(ET.tostring(child, encoding="unicode"))
    inner = "".join(parts).replace(f' xmlns:ns0="{SVG_NS}"', "").replace("ns0:", "")

    attrs = " ".join(f'{k}="{v}"' for k, v in inherited.items())
    payload = {
        "inner": f"<g {attrs}>{inner}</g>",
        "anchors": anchors,
        "dirs": dirs,
        "size": (vw, vh),
        "shell": shell_box,
    }
    _cache[symbol_id] = payload
    return payload


def load(symbol_id: str) -> Tuple[str, Dict[str, Tuple[float, float]]]:
    """(inner_svg_markup, anchors) for a symbol, cached."""
    d = _read(symbol_id)
    return d["inner"], d["anchors"]


def anchors(symbol_id: str) -> Dict[str, Tuple[float, float]]:
    return dict(_read(symbol_id)["anchors"])


def anchor(symbol_id: str, name: str) -> Tuple[float, float]:
    a = _read(symbol_id)["anchors"]
    if name not in a:
        raise SymbolError(f"{symbol_id!r} has no anchor {name!r}; it has {sorted(a)}")
    return a[name]


def size(symbol_id: str) -> Tuple[float, float]:
    """The symbol's viewBox extents, in its own units."""
    return _read(symbol_id)["size"]


def bbox(symbol_id: str, at=(0.0, 0.0), scale: float = 1.0) -> Tuple[float, float, float, float]:
    """Sheet-space (x0, y0, x1, y1) the symbol occupies. Used by check_layout.py."""
    w, h = size(symbol_id)
    return (at[0], at[1], at[0] + w * scale, at[1] + h * scale)


def shell(symbol_id: str, at=(0.0, 0.0), scale: float = 1.0):
    """Sheet-space (x0, y0, x1, y1) of the straight shell, or None.

    A liquid level belongs inside this box: outside it you are on head curvature,
    where a level line or a nozzle floats off the vessel.
    """
    box = _read(symbol_id)["shell"]
    if box is None:
        return None
    x0, y0, x1, y1 = box
    return (at[0] + x0 * scale, at[1] + y0 * scale,
            at[0] + x1 * scale, at[1] + y1 * scale)


_NOZZLE_RE = re.compile(
    r'<g\b[^>]*\bdata-nozzle="([^"]+)"[^>]*>.*?</g>', re.S)


def hide_nozzles(markup: str, keep) -> str:
    """Drop the drawn stub and flange of every nozzle not in `keep`.

    A nozzle with nothing connected to it is not drawn on a real sheet - it
    reads as a line someone forgot to finish. Symbols publish every anchor they
    have so a drawing can choose; only the ones actually used get drawn.
    """
    keep = set(keep)
    return _NOZZLE_RE.sub(lambda m: m.group(0) if m.group(1) in keep else "",
                          markup)


def place(symbol_id: str, at=(0.0, 0.0), scale: float = 1.0,
          rotate: float = 0.0, about=None, gid: str | None = None,
          extra: str = "", keep_nozzles=None) -> str:
    """Position a symbol. `at` is where the symbol origin lands on the sheet.

    rotate is degrees clockwise about `about` - an anchor name, an (x, y) point in
    symbol units, or the symbol origin when None. Rotating a valve onto a vertical
    line, or flipping one so its actuator sits below the line, is the main use.
    """
    inner, anc = load(symbol_id)
    tx, ty = at
    t = [f"translate({tx:g},{ty:g})"]
    if rotate:
        if about is None:
            t.append(f"rotate({rotate:g})")
        else:
            cx, cy = anc[about] if isinstance(about, str) else about
            t.append(f"rotate({rotate:g},{cx:g},{cy:g})")
    if scale != 1.0:
        t.append(f"scale({scale:g})")
    if keep_nozzles is not None:
        inner = hide_nozzles(inner, keep_nozzles)
    idattr = f' id="{gid}"' if gid else ""
    ex = f" {extra}" if extra else ""
    return (f'<g{idattr} transform="{" ".join(t)}" '
            f'data-symbol="{symbol_id}"{ex}>{inner}</g>')


def compose(body_id: str, actuator_id: str, at=(0.0, 0.0), scale: float = 1.0,
            gid: str | None = None) -> str:
    """Stack an actuator on a valve body by matching their stem anchors."""
    bx, by = anchor(body_id, "stem")
    ax, ay = anchor(actuator_id, "stem")
    dx, dy = bx - ax, by - ay
    inner = (place(body_id) +
             f'<g transform="translate({dx:g},{dy:g})">{load(actuator_id)[0]}</g>')
    tx, ty = at
    t = f"translate({tx:g},{ty:g})" + (f" scale({scale:g})" if scale != 1.0 else "")
    idattr = f' id="{gid}"' if gid else ""
    return f'<g{idattr} transform="{t}" data-symbol="{body_id}+{actuator_id}">{inner}</g>'


_TEXT_RE = re.compile(r'<text\b[^>]*\by="([-\d.]+)"[^>]*>.*?</text>', re.S)


def flip_vertical(markup: str, axis_y: float) -> str:
    """Mirror markup about the horizontal line y=axis_y.

    Use this to move a valve actuator to the other side of the process line. A
    mirror is the right operation and a 180 degree rotation is not: the mirror
    leaves the inlet and outlet exactly where they are, because both sit on the
    axis, and only the stem and actuator change sides.

    Any <text> inside is wrapped in its own counter-mirror, so the M on a motor
    actuator stays readable instead of coming out upside down.
    """
    def repl(m):
        y = float(m.group(1))
        return f'<g transform="translate(0,{2*y:g}) scale(1,-1)">{m.group(0)}</g>'
    inner = _TEXT_RE.sub(repl, markup)
    return f'<g transform="translate(0,{2*axis_y:g}) scale(1,-1)">{inner}</g>'


def flip_anchors(anchors_dict, axis_y: float):
    """Anchors after flip_vertical about the same axis. Facings flip with them."""
    return {k: (p.flipped_y(axis_y) if isinstance(p, Port)
                else Port(p[0], 2 * axis_y - p[1], "up", k))
            for k, p in anchors_dict.items()}


_TEXT_X_RE = re.compile(r'<text\b[^>]*\bx="([-\d.]+)"[^>]*>.*?</text>', re.S)


def flip_horizontal(markup: str, axis_x: float) -> str:
    """Mirror markup about the vertical line x=axis_x.

    Reverses which side a symbol's nozzles face - a column whose reboiler return
    swaps to the left, an exchanger whose channel head faces the sheet edge. The
    symbol files call this out where it matters ("mirror about the body centre to
    reverse flow"). Text is counter-mirrored so it stays readable.
    """
    def repl(m):
        x = float(m.group(1))
        return f'<g transform="translate({2*x:g},0) scale(-1,1)">{m.group(0)}</g>'
    inner = _TEXT_X_RE.sub(repl, markup)
    return f'<g transform="translate({2*axis_x:g},0) scale(-1,1)">{inner}</g>'


def flip_anchors_x(anchors_dict, axis_x: float):
    """Anchors after flip_horizontal about the same axis. Facings flip with them."""
    return {k: (p.flipped_x(axis_x) if isinstance(p, Port)
                else Port(2 * axis_x - p[0], p[1], "left", k))
            for k, p in anchors_dict.items()}


def fit(symbol_id: str, box) -> Tuple[Tuple[float, float], float]:
    """(at, scale) placing the symbol uniformly inside box=(x0,y0,x1,y1), centred.

    Aspect ratio is preserved, so a box shaped differently from the symbol leaves
    slack on two sides rather than stretching the geometry.
    """
    x0, y0, x1, y1 = box
    w, h = size(symbol_id)
    bw, bh = abs(x1 - x0), abs(y1 - y0)
    if w <= 0 or h <= 0:
        raise SymbolError(f"{symbol_id!r} has a degenerate viewBox")
    s = min(bw / w, bh / h)
    at = (min(x0, x1) + (bw - w * s) / 2.0, min(y0, y1) + (bh - h * s) / 2.0)
    return at, s


def place_fit(symbol_id: str, box, gid: str | None = None):
    """(markup, anchors) for a symbol fitted into a sheet box.

    anchors are already in sheet coordinates, so a caller routes pipes straight
    from them without re-deriving nozzle positions.
    """
    at, s = fit(symbol_id, box)
    markup = place(symbol_id, at=at, scale=s, gid=gid)
    return markup, sheet_anchors(symbol_id, at=at, scale=s)


def anchor_dir(symbol_id: str, name: str) -> str:
    """Which way a nozzle faces: 'left', 'right', 'up', or 'down'.

    Read from data-anchor-dir-<name> when the file declares one, otherwise
    inferred from where the anchor sits on the symbol frame - an anchor on the
    left edge faces left, one on the bottom edge faces down. Inference covers
    almost every symbol, so only genuinely odd nozzles need the attribute.

    This is what stops a line being routed into the back of a nozzle. A pump
    whose suction faces left must be approached from the left; run the pipe in
    from the right and it crosses the pump body and terminates on the far side,
    which is exactly the stray arrowhead that looks like it leads nowhere.
    """
    d = _read(symbol_id)
    declared = d["dirs"].get(name)
    if declared:
        return declared
    x, y = anchor(symbol_id, name)
    w, h = d["size"]
    # Distance to each edge, normalised so a wide symbol does not always
    # resolve to left/right.
    gaps = {"left": x / w, "right": (w - x) / w,
            "up": y / h, "down": (h - y) / h}
    return min(gaps, key=gaps.get)


def sheet_anchor(symbol_id: str, name: str, at=(0.0, 0.0), scale: float = 1.0):
    """Where an anchor ends up on the sheet after place(). Use this to start a pipe."""
    ax, ay = anchor(symbol_id, name)
    return (at[0] + ax * scale, at[1] + ay * scale)


def sheet_anchors(symbol_id: str, at=(0.0, 0.0), scale: float = 1.0):
    """Every anchor as a Port in sheet coordinates, carrying its facing direction."""
    return {n: Port(at[0] + x * scale, at[1] + y * scale,
                    anchor_dir(symbol_id, n), n)
            for n, (x, y) in _read(symbol_id)["anchors"].items()}


def catalog():
    """Every symbol id on disk, sorted."""
    out = []
    for dirpath, _, files in os.walk(SYMBOL_ROOT):
        for f in sorted(files):
            if f.endswith(".svg"):
                rel = os.path.relpath(os.path.join(dirpath, f), SYMBOL_ROOT)
                out.append(rel[:-4].replace(os.sep, "/"))
    return sorted(out)


def category(symbol_id: str) -> str:
    """Top-level folder, used for grouping in the index and the contact sheet."""
    head = symbol_id.split("/")[0]
    if symbol_id.startswith("valves/bodies/"):
        return "valve bodies"
    if symbol_id.startswith("valves/actuators/"):
        return "actuators"
    return head


# Symbols that legitimately carry no anchors would be a bug in this library:
# everything either connects to a pipe or stacks on a valve stem.
def check() -> int:
    """Audit the library. Returns the number of problems found."""
    problems = []
    ids = catalog()
    if not ids:
        problems.append(f"no symbols found under {SYMBOL_ROOT}")

    for sid in ids:
        try:
            d = _read(sid)
        except SymbolError as e:
            problems.append(f"{sid}: {e}")
            continue
        if not d["anchors"]:
            problems.append(f"{sid}: no data-anchor-* attributes - nothing can connect to it")
        w, h = d["size"]
        for name, (ax, ay) in d["anchors"].items():
            if not (0 <= ax <= w and 0 <= ay <= h):
                problems.append(f"{sid}: anchor {name} at ({ax},{ay}) is outside the viewBox {w}x{h}")

    # Valve bodies and actuators must share the frame, or compose() silently offsets.
    for sid in ids:
        if sid.startswith("valves/bodies/") or sid.startswith("valves/actuators/"):
            a = _read(sid)["anchors"]
            if a.get("stem") != (24.0, 20.0):
                problems.append(f"{sid}: stem anchor is {a.get('stem')}, expected (24, 20)")

    # Equipment with several nozzles must wrap each one in <g data-nozzle="name">
    # so a drawing can drop the ones nothing connects to. A vessel drawn with
    # spare nozzles hanging off it looks unfinished.
    advisory = []
    for sid in ids:
        if not sid.startswith("equipment/"):
            continue
        d = _read(sid)
        names = set(d["anchors"])
        drawn = set(re.findall(r'data-nozzle="([^"]+)"', d["inner"]))
        missing = names - drawn
        if len(names) > 2 and missing:
            advisory.append(f"{sid}: nozzles not individually grouped, so they "
                            f"cannot be pruned when unused: {sorted(missing)}")

    if os.path.isfile(MANIFEST):
        with open(MANIFEST, encoding="utf-8") as fh:
            man = json.load(fh)
        listed = {s["id"] for s in man.get("symbols", [])}
        for missing in sorted(set(ids) - listed):
            problems.append(f"{missing}: on disk but not in manifest.json")
        for stale in sorted(listed - set(ids)):
            problems.append(f"{stale}: in manifest.json but no file on disk")
    else:
        problems.append("manifest.json is missing - run --build-manifest")

    for p in problems:
        print(f"FAIL  {p}")
    for a in advisory:
        print(f"NOTE  {a}")
    print(f"\n{len(ids)} symbols, {len(problems)} problems, "
          f"{len(advisory)} advisories")
    return len(problems)


def build_manifest(version="1.0.0"):
    """Regenerate manifest.json from the files on disk. The SVGs are the truth."""
    symbols = []
    for sid in catalog():
        d = _read(sid)
        w, h = d["size"]
        symbols.append({
            "id": sid,
            "file": sid + ".svg",
            "category": category(sid),
            "size": [w, h],
            "anchors": {k: [x, y] for k, (x, y) in sorted(d["anchors"].items())},
        })
    man = {
        "name": "pfd-generator symbols",
        "version": version,
        "license": "CC0-1.0",
        "count": len(symbols),
        "frame": {
            "valve_process_line_y": 32,
            "valve_faces_x": [4, 44],
            "stem_anchor": [24, 20],
            "note": "Valve bodies and actuators share one 48-wide frame. "
                    "compose() overlays them with zero translation.",
        },
        "classes": {
            "pid-bg": "opaque fill that occludes whatever the symbol sits on top of",
            "pid-fill": "shell tint for vessel interiors",
            "pid-aid": "drafting aid - tangent lines, liquid levels; safe to delete",
            "pid-flange": "nozzle flange ticks; safe to delete",
        },
        "symbols": symbols,
    }
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, indent=2)
        fh.write("\n")
    print(f"wrote {MANIFEST} ({len(symbols)} symbols)")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--build-manifest":
        build_manifest()
    elif arg == "--check":
        sys.exit(1 if check() else 0)
    else:
        for sid in catalog():
            d = _read(sid)
            w, h = d["size"]
            print(f"{sid:42s} {int(w):4d}x{int(h):<4d} {sorted(d['anchors'])}")
