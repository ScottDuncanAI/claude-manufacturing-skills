"""Bounding-box collision pass over a finished sheet.

    python check_layout.py out.svg

Catches the defects that are obvious in a rendered PNG but easy to miss while
writing coordinates: a balloon sitting on a valve, a tag printed over a symbol,
a label off the sheet, a symbol placed in a box shaped nothing like it.

It is a screen, not a proof. It works on axis-aligned boxes, so it will not see a
pipe threaded through a gap, and it does not know which overlaps you meant. Read
the report, then still look at the drawing - the render step in SKILL.md is not
optional because this script exists.

Exit code is the number of findings, so it can gate a build.
"""

from __future__ import annotations

import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import symbols  # noqa: E402
from pid_lib import text_width  # noqa: E402

SVG_NS = "http://www.w3.org/2000/svg"

# Overlaps smaller than this are touching, not colliding - a valve body sitting on
# the pipe it interrupts is correct, and its tag sitting just clear of it is too.
TOL = 3.0
# Text is the exception: a label grazing a line by a unit or two still reads as
# struck through, so it gets almost no tolerance.
TEXT_TOL = 0.5
# A symbol fitted into a box far off its own proportions leaves visible slack.
SLACK_WARN = 0.28
# How close a crossing must be to a jump arc to count as jumped.
JUMP_TOL = 18.0
# How far a tag may sit from the symbol it names before it reads as unattached.
# Calibrated on a 1700-wide sheet: ~7% of the width. Tighter than this and every
# tag that dodged a line trips it; looser and a genuinely orphaned tag passes.
TAG_GAP = 120.0


def _cross(a0, a1, b0, b1):
    """Intersection of two axis-aligned segments, or None. Shared endpoints and
    collinear overlaps are tees and branches, not crossings."""
    a_h = abs(a0[1] - a1[1]) < 1e-6
    b_h = abs(b0[1] - b1[1]) < 1e-6
    if a_h == b_h:
        return None                      # parallel: a tee or a shared run
    h0, h1, v0, v1 = (a0, a1, b0, b1) if a_h else (b0, b1, a0, a1)
    x, y = v0[0], h0[1]
    if not (min(h0[0], h1[0]) + 1 < x < max(h0[0], h1[0]) - 1):
        return None
    if not (min(v0[1], v1[1]) + 1 < y < max(v0[1], v1[1]) - 1):
        return None
    return (x, y)


def _num(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def _overlap(a, b, tol=TOL):
    """Area-ish overlap of two (x0, y0, x1, y1) boxes, shrunk by `tol`."""
    ox = min(a[2], b[2]) - max(a[0], b[0]) - tol
    oy = min(a[3], b[3]) - max(a[1], b[1]) - tol
    return (ox, oy) if ox > 0 and oy > 0 else None


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(m, n):
    """Compose two affines: apply n first, then m. (a, b, c, d, e, f) as in SVG."""
    a1, b1, c1, d1, e1, f1 = m
    a2, b2, c2, d2, e2, f2 = n
    return (a1 * a2 + c1 * b2,
            b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2,
            b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1,
            b1 * e2 + d1 * f2 + f1)


def _parse_transform(t):
    """One transform attribute -> affine. Handles translate, scale, rotate, matrix.

    A full affine rather than a translate+scale shortcut, because the library
    mirrors valves (scale(1,-1)) to move an actuator below the line and rotates
    them onto vertical runs. A parser that bails on those silently stops checking
    the most common symbol on the sheet.
    """
    import math
    m = IDENTITY
    if not t:
        return m
    for kind, args in re.findall(r"(translate|scale|rotate|matrix)\(([^)]*)\)", t):
        p = [_num(v) for v in re.split(r"[,\s]+", args.strip()) if v != ""]
        if kind == "translate":
            n = (1, 0, 0, 1, p[0] if p else 0, p[1] if len(p) > 1 else 0)
        elif kind == "scale":
            a = p[0] if p else 1
            b = p[1] if len(p) > 1 else a
            n = (a, 0, 0, b, 0, 0)
        elif kind == "rotate":
            ang = math.radians(p[0] if p else 0)
            co, si = math.cos(ang), math.sin(ang)
            n = (co, si, -si, co, 0, 0)
            if len(p) >= 3:
                cx, cy = p[1], p[2]
                n = _mul((1, 0, 0, 1, cx, cy), _mul(n, (1, 0, 0, 1, -cx, -cy)))
        else:  # matrix
            n = tuple(p[:6]) if len(p) >= 6 else IDENTITY
        m = _mul(m, n)
    return m


def _chain(node_chain):
    m = IDENTITY
    for t in node_chain:
        m = _mul(m, _parse_transform(t))
    return m


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _box_under(m, w, h):
    """Axis-aligned bounding box of a w x h symbol placed under affine m."""
    pts = [_apply(m, x, y) for x, y in ((0, 0), (w, 0), (0, h), (w, h))]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _scale_of(m):
    """Uniform-ish scale factor, for turning font-size into sheet units."""
    a, b, c, d, _, _ = m
    return max(1e-6, abs(a * d - b * c) ** 0.5)


_CMD_RE = re.compile(r"([MLA])\s*([-\d.,\s]*)")


def _path_points(d_attr, m):
    """Vertices of an orthogonal pipe path, in sheet coordinates.

    Arc segments are line jumps; their endpoint is taken and the hop ignored,
    which is right for collision purposes - the hop is where the line is
    deliberately not there.
    """
    pts, hops = [], []
    for cmd, args in _CMD_RE.findall(d_attr or ""):
        v = [_num(t) for t in re.split(r"[,\s]+", args.strip()) if t]
        if cmd in "ML" and len(v) >= 2:
            pts.append(_apply(m, v[0], v[1]))
        elif cmd == "A" and len(v) >= 7:
            end = _apply(m, v[5], v[6])
            if pts:
                hops.append(((pts[-1][0] + end[0]) / 2, (pts[-1][1] + end[1]) / 2))
            pts.append(end)
    return pts, hops


def _seg_boxes(pts, halfwidth):
    """Each segment of a path as a thin (x0,y0,x1,y1) box."""
    out = []
    for i in range(1, len(pts)):
        (x0, y0), (x1, y1) = pts[i - 1], pts[i]
        out.append((min(x0, x1) - halfwidth, min(y0, y1) - halfwidth,
                    max(x0, x1) + halfwidth, max(y0, y1) + halfwidth))
    return out


def collect(svg_path):
    """(symbols, texts, pipes, sheet) found on the sheet, in sheet coordinates."""
    root = ET.parse(svg_path).getroot()
    vb = root.get("viewBox", "0 0 1400 940").replace(",", " ").split()
    sheet = (_num(vb[0]), _num(vb[1]), _num(vb[2]), _num(vb[3]))

    placed, texts, pipes, thin = [], [], [], []

    def walk(node, chain):
        for child in node:
            tag = child.tag.replace(f"{{{SVG_NS}}}", "")
            t = child.get("transform")
            sid = child.get("data-symbol")
            if sid and "+" in sid:
                sid = sid.split("+")[0]
            if sid:
                m = _chain(chain + [t])
                try:
                    w, h = symbols.size(sid)
                except symbols.SymbolError:
                    w = h = None
                if w is not None:
                    fb = child.get("data-fit-box")
                    shb = child.get("data-shell-box")
                    frame = _box_under(m, w, h)
                    placed.append({
                        "id": sid,
                        "box": frame,
                        # The visible body. A frame carries empty margin - up to
                        # 50 units on a column - and a label sitting in that
                        # margin is not on the equipment.
                        "body": tuple(_num(v) for v in shb.split(",")) if shb else frame,
                        "ar": w / h,
                        "scale": _scale_of(m),
                        "fit_box": tuple(_num(v) for v in fb.split(",")) if fb else None,
                    })
                # do not descend into a placed symbol - its children are its own
                continue
            if tag == "text":
                m = _chain(chain + [t])
                sc = _scale_of(m)
                x, y = _apply(m, _num(child.get("x")), _num(child.get("y")))
                size = _num(child.get("font-size"), 10) * sc
                s = "".join(child.itertext())
                bold = child.get("font-weight") == "bold"
                w = text_width(s, size, bold)
                anchor = child.get("text-anchor", "start")
                x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
                own = child.get("data-owner")
                texts.append({
                    "s": s.strip(),
                    "box": (x0, y - size * 0.8, x0 + w, y + size * 0.25),
                    # tags inside a balloon, level labels inside a vessel
                    "inside": child.get("data-inside") == "1",
                    # box of the symbol this tag names, when it names one
                    "owner": tuple(_num(v) for v in own.split(",")) if own else None,
                })
                continue
            if tag == "line" and child.get("stroke") not in (None, "none"):
                # Impulse leads and legend swatches. Collected separately: they
                # are short stubs that legitimately stop in space, so they feed
                # the label check but not the dangling-endpoint check.
                m = _chain(chain + [t])
                p0 = _apply(m, _num(child.get("x1")), _num(child.get("y1")))
                p1 = _apply(m, _num(child.get("x2")), _num(child.get("y2")))
                thin.append({"pts": [p0, p1],
                             "w": _num(child.get("stroke-width"), 1.2) * _scale_of(m),
                             "signal": False})
                continue
            if tag == "path" and child.get("stroke") not in (None, "none"):
                m = _chain(chain + [t])
                pts, hops = _path_points(child.get("d"), m)
                if len(pts) >= 2:
                    dash = child.get("stroke-dasharray")
                    pipes.append({
                        "pts": pts,
                        "hops": hops,
                        "signal": bool(dash),
                        # a coil or dip pipe: legitimately inside its equipment
                        "internal": child.get("data-internal") == "1",
                        "arrow": bool(child.get("marker-end")),
                        "w": _num(child.get("stroke-width"), 2.4) * _scale_of(m),
                    })
                continue
            walk(child, chain + [t])

    walk(root, [])
    return placed, texts, pipes, thin, sheet


def check(svg_path, border=20.0):
    placed, texts, pipes, thin, sheet = collect(svg_path)
    sx0, sy0, sw, sh = sheet
    findings = []

    inner = (sx0 + border, sy0 + border, sx0 + sw - border, sy0 + sh - border)

    # 1. symbol on symbol
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            # Bodies, not frames. A balloon sitting in a symbol's empty frame
            # margin is not touching the equipment, and reporting it pushes
            # instruments further away than they should be.
            ov = _overlap(a["body"], b["body"])
            if ov:
                findings.append(
                    f"symbols overlap: {a['id']} and {b['id']} "
                    f"share {ov[0]:.0f}x{ov[1]:.0f} at "
                    f"({max(a['box'][0], b['box'][0]):.0f},"
                    f"{max(a['box'][1], b['box'][1]):.0f})")

    # 2. text printed over a symbol
    for t in texts:
        if not t["s"] or t["inside"]:
            continue
        for p in placed:
            ov = _overlap(t["box"], p["body"])
            if ov:
                findings.append(
                    f"label over symbol: {t['s']!r} sits on {p['id']} "
                    f"at ({t['box'][0]:.0f},{t['box'][1]:.0f})")
                break

    # 3. a fixed-aspect symbol asked to fill a box shaped nothing like it
    for p in placed:
        fb = p["fit_box"]
        if not fb:
            continue
        bw, bh = abs(fb[2] - fb[0]), abs(fb[3] - fb[1])
        gw = p["box"][2] - p["box"][0]
        gh = p["box"][3] - p["box"][1]
        if bw <= 0 or bh <= 0:
            continue
        slack = max(1.0 - gw / bw, 1.0 - gh / bh)
        if slack > SLACK_WARN:
            want = "taller and narrower" if gw / bw < gh / bh else "shorter and wider"
            findings.append(
                f"loose fit: {p['id']} fills only {(1-slack)*100:.0f}% of the box it "
                f"was given and sits centred in the rest - the box wants to be {want}, "
                f"nearer its natural {p['ar']:.2f} aspect")

    # 4. a label sitting on top of a line
    for t in texts:
        if not t["s"] or t["inside"]:
            continue
        for pipe in pipes + thin:
            hit = False
            for seg in _seg_boxes(pipe["pts"], pipe["w"] / 2.0 + 1.0):
                if _overlap(t["box"], seg, TEXT_TOL):
                    hit = True
                    break
            if hit:
                kind = "signal" if pipe["signal"] else "pipe"
                findings.append(
                    f"label under a line: {t['s']!r} sits on a {kind} at "
                    f"({t['box'][0]:.0f},{t['box'][1]:.0f})")
                break

    # 5. a line ending in open space. An endpoint is legitimate where it meets a
    #    symbol, another line (a tee), or the sheet boundary - and a boundary
    #    stub only counts if it carries a destination label, which is the
    #    convention an unlabelled stub breaks.
    MARGIN = 150.0
    for pipe in pipes:
        if pipe.get("internal"):
            continue
        for end, label in ((pipe["pts"][0], "starts"), (pipe["pts"][-1], "ends")):
            at_edge = (end[0] <= inner[0] + MARGIN or end[0] >= inner[2] - MARGIN
                       or end[1] <= inner[1] + MARGIN or end[1] >= inner[3] - MARGIN)
            if at_edge:
                labelled = any(
                    abs((t["box"][0] + t["box"][2]) / 2 - end[0]) < 220
                    and abs((t["box"][1] + t["box"][3]) / 2 - end[1]) < 40
                    for t in texts if t["s"])
                if not labelled and not pipe["signal"]:
                    findings.append(
                        f"line {label} at the sheet boundary ({end[0]:.0f},"
                        f"{end[1]:.0f}) with no destination label")
                continue
            near_symbol = any(
                p["box"][0] - 8 <= end[0] <= p["box"][2] + 8
                and p["box"][1] - 8 <= end[1] <= p["box"][3] + 8
                for p in placed)
            if near_symbol:
                continue
            near_line = False
            for other in pipes:
                if other is pipe:
                    continue
                for seg in _seg_boxes(other["pts"], 4.0):
                    if seg[0] <= end[0] <= seg[2] and seg[1] <= end[1] <= seg[3]:
                        near_line = True
                        break
                if near_line:
                    break
            if not near_line:
                kind = "signal" if pipe["signal"] else "line"
                findings.append(
                    f"{kind} {label} in open space at ({end[0]:.0f},{end[1]:.0f}) - "
                    f"not on a symbol, a sheet edge, or another line")

    # 6. a line that terminates on a symbol but crosses its body to get there.
    #    Signals are included: a controller output that runs up through the valve
    #    it drives, to come back down onto the actuator, is exactly this defect
    #    and its arrowhead ends up entering from the wrong side.
    for pipe in pipes:
        if pipe.get("internal"):
            continue
        for end in (pipe["pts"][0], pipe["pts"][-1]):
            seg = (pipe["pts"][1] if end is pipe["pts"][0] else pipe["pts"][-2])
            for p in placed:
                bx0, by0, bx1, by1 = p["box"]
                if not (bx0 - 8 <= end[0] <= bx1 + 8 and by0 - 8 <= end[1] <= by1 + 8):
                    continue
                ox = min(max(end[0], seg[0]), bx1) - max(min(end[0], seg[0]), bx0)
                oy = min(max(end[1], seg[1]), by1) - max(min(end[1], seg[1]), by0)
                depth = max(0.0, min(ox, bx1 - bx0)) if abs(end[1] - seg[1]) < 1 \
                    else max(0.0, min(oy, by1 - by0))
                span = (bx1 - bx0) if abs(end[1] - seg[1]) < 1 else (by1 - by0)
                if span > 0 and depth > 0.45 * span:
                    findings.append(
                        f"line crosses {p['id']} to reach its own connection at "
                        f"({end[0]:.0f},{end[1]:.0f}) - approach the nozzle from "
                        f"the side it faces")
                break

    # 6b. a line that runs past its own endpoint and doubles back onto it.
    #     Always means the line approached from the side the connection does not
    #     face, so it had to overshoot and reverse to land the arrowhead.
    for pipe in pipes:
        if pipe.get("internal"):
            continue
        pts = pipe["pts"]
        if len(pts) < 3:
            continue
        for a, b, c in ((pts[2], pts[1], pts[0]), (pts[-3], pts[-2], pts[-1])):
            same_x = abs(a[0] - b[0]) < 1e-6 and abs(b[0] - c[0]) < 1e-6
            same_y = abs(a[1] - b[1]) < 1e-6 and abs(b[1] - c[1]) < 1e-6
            if same_x and not (min(a[1], c[1]) <= b[1] <= max(a[1], c[1])):
                over = min(abs(b[1] - a[1]), abs(b[1] - c[1]))
            elif same_y and not (min(a[0], c[0]) <= b[0] <= max(a[0], c[0])):
                over = min(abs(b[0] - a[0]), abs(b[0] - c[0]))
            else:
                continue
            kind = "signal" if pipe["signal"] else "line"
            findings.append(
                f"{kind} overshoots its connection by {over:.0f} and doubles "
                f"back at ({c[0]:.0f},{c[1]:.0f}) - it approached from the side "
                f"the connection does not face")

    # 7. two process lines crossing with no jump
    #    A jump is emitted as an arc, so the path carries a gap there; a crossing
    #    with no gap is two lines drawn straight through each other.
    hops = []
    for pipe in pipes:
        hops.extend(pipe.get("hops", []))
    for i, p in enumerate(pipes):
        if p["signal"]:
            continue
        for q in pipes[i + 1:]:
            if q["signal"]:
                continue
            for a0, a1 in zip(p["pts"], p["pts"][1:]):
                for b0, b1 in zip(q["pts"], q["pts"][1:]):
                    x = _cross(a0, a1, b0, b1)
                    if not x:
                        continue
                    if any(abs(hx - x[0]) < JUMP_TOL and abs(hy - x[1]) < JUMP_TOL
                           for hx, hy in hops):
                        continue
                    findings.append(
                        f"process lines cross with no jump at "
                        f"({x[0]:.0f},{x[1]:.0f})")

    # 8. a tag that has drifted away from the thing it names
    for t in texts:
        owner = t.get("owner")
        if not owner:
            continue
        tx = (t["box"][0] + t["box"][2]) / 2
        ty = (t["box"][1] + t["box"][3]) / 2
        dx = max(owner[0] - tx, 0, tx - owner[2])
        dy = max(owner[1] - ty, 0, ty - owner[3])
        gap = (dx * dx + dy * dy) ** 0.5
        if gap > TAG_GAP:
            findings.append(
                f"tag far from its symbol: {t['s']!r} is {gap:.0f} from the "
                f"symbol it labels - a reader has to guess which one it belongs to")

    # 9. anything outside the drawing border
    for t in texts:
        b = t["box"]
        if t["s"] and (b[0] < inner[0] or b[1] < inner[1]
                       or b[2] > inner[2] or b[3] > inner[3]):
            findings.append(
                f"label outside the border: {t['s']!r} at "
                f"({b[0]:.0f},{b[1]:.0f})-({b[2]:.0f},{b[3]:.0f})")
    for p in placed:
        b = p["box"]
        if (b[0] < inner[0] or b[1] < inner[1]
                or b[2] > inner[2] or b[3] > inner[3]):
            findings.append(
                f"symbol outside the border: {p['id']} at "
                f"({b[0]:.0f},{b[1]:.0f})-({b[2]:.0f},{b[3]:.0f})")

    for f in findings:
        print(f"FAIL  {f}")
    print(f"\n{len(placed)} symbols, {len(texts)} labels, {len(pipes)} lines, "
          f"{len(findings)} findings")
    return len(findings)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(check(sys.argv[1]))
