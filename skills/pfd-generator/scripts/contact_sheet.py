"""Tile every symbol in the library onto one sheet, grouped by category.

    python contact_sheet.py ../examples/symbol-library.svg [--dots]

--dots marks each declared connection point, which is the fastest way to see that
a new symbol's anchors land on its flange ticks and faces rather than near them.

This is a documentation and review tool, not part of drawing a P&ID.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import symbols  # noqa: E402

CELL_W, CELL_H = 190, 210
COLS = 6
INK = "#343a46"
SUB = "#5a6472"
HAIR = "#d7dce3"
DOT = "#c2703a"

STYLE = (".pid-bg{fill:#ffffff}.pid-fill{fill:#f7f8fa}"
         ".pid-aid{opacity:.7}.pid-flange{stroke:currentColor}")

ORDER = ["instruments", "valve bodies", "actuators", "valves",
         "equipment", "fittings"]

# A body is never drawn alone on a real sheet, so it is not drawn alone here
# either - a bare body previews with a stem ending in mid-air, which reads as a
# broken symbol. Each is shown with the actuator it is normally paired with.
DEFAULT_ACTUATOR = {
    "valves/bodies/gate": "valves/actuators/handwheel",
    "valves/bodies/globe": "valves/actuators/diaphragm",
    "valves/bodies/ball": "valves/actuators/lever",
    "valves/bodies/butterfly": "valves/actuators/motor",
    "valves/bodies/plug": "valves/actuators/lever",
    "valves/bodies/diaphragm": "valves/actuators/handwheel",
    "valves/bodies/three-way": "valves/actuators/diaphragm",
}


def build(dots=False):
    ids = symbols.catalog()
    groups = {}
    for sid in ids:
        groups.setdefault(symbols.category(sid), []).append(sid)
    ordered = ([g for g in ORDER if g in groups]
               + [g for g in sorted(groups) if g not in ORDER])

    out, y = [], 96
    for g in ordered:
        members = groups[g]
        out.append(f'<text x="40" y="{y}" font-size="15" font-weight="bold" '
                   f'fill="{INK}" letter-spacing="0.6">{g.upper()}</text>')
        y += 18
        rows = (len(members) + COLS - 1) // COLS
        for r in range(rows):
            for c, sid in enumerate(members[r * COLS:(r + 1) * COLS]):
                cx, cy = 40 + c * CELL_W, y + r * CELL_H
                out.append(f'<rect x="{cx}" y="{cy}" width="{CELL_W-14}" '
                           f'height="{CELL_H-30}" fill="none" stroke="{HAIR}"/>')
                box = (cx + 22, cy + 16, cx + CELL_W - 36, cy + CELL_H - 66)
                act = DEFAULT_ACTUATOR.get(sid)
                if act:
                    at, s = symbols.fit(sid, box)
                    out.append(symbols.compose(sid, act, at=at, scale=s))
                    anc = symbols.sheet_anchors(sid, at=at, scale=s)
                else:
                    markup, anc = symbols.place_fit(sid, box)
                    out.append(markup)
                if dots:
                    for ax, ay in anc.values():
                        out.append(f'<circle cx="{ax:g}" cy="{ay:g}" r="2.6" '
                                   f'fill="{DOT}" stroke="none"/>')
                mid = cx + (CELL_W - 14) / 2
                out.append(f'<text x="{mid}" y="{cy + CELL_H - 44}" font-size="11.5" '
                           f'fill="{INK}" text-anchor="middle">{sid.split("/")[-1]}</text>')
                out.append(f'<text x="{mid}" y="{cy + CELL_H - 30}" font-size="8.5" '
                           f'fill="{SUB}" text-anchor="middle">{sid.rsplit("/", 1)[0]}</text>')
        y += rows * CELL_H + 14

    w, h = 40 + COLS * CELL_W + 26, int(y + 30)
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" '
            f'font-family="\'Helvetica Neue\', Helvetica, Arial, sans-serif">'
            f'<style>{STYLE}</style>'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>'
            f'<text x="40" y="46" font-size="24" font-weight="bold" fill="{INK}">'
            f'PFD symbol library</text>'
            f'<text x="40" y="68" font-size="12" fill="{SUB}">'
            f'{len(ids)} symbols, drawn from scratch, inspired by ISA-5.1 and '
            f'ISO 10628 rather than copied from them. CC0-1.0.</text>')
    return head + "".join(out) + "</svg>", w, h


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    svg, w, h = build(dots="--dots" in sys.argv)
    with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as f:
        f.write(svg)
    print(f"{sys.argv[1]}  {w}x{h}  ({len(symbols.catalog())} symbols)")
