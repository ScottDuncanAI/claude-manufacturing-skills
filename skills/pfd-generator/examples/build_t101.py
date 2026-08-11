"""Build the T-101 heated agitated tank example.

    python build_t101.py t-101-agitated-tank.svg

Continuously stirred tank heated by an internal steam coil. Two loops:
temperature on the steam to the coil, level on the outlet.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from pid_lib import PID  # noqa: E402

W, H = 1500, 1000
EDGE = 1420

# Elevation bands -------------------------------------------------------------
Y_FEED = 170         # feed header across the top
Y_TIC = 225          # temperature controller output to the steam valve
Y_STEAM = None       # set from the tank's own coil nozzle
Y_COND = 690         # condensate return
Y_PROD = 790         # product to storage
Y_LIC = 890          # level controller output, under everything

# Corridors -------------------------------------------------------------------
X_TRAP = 1150        # condensate drop through the steam trap

d = PID(W, H)
d.title("T-101 HEATED AGITATED TANK",
        "Steam coil heating | Temperature control on steam | Level control on outlet")

# --- equipment ---------------------------------------------------------------
tank = d.symbol("equipment/tank-agitated", box=(500, 240, 760, 635), gid="T-101")
# Kept well above the coil nozzles on the same side.
d.equip_tag("T-101", service="AGITATED TANK", detail="AG-101 top-entry turbine",
            of=tank, side="right", along=-120)

Y_STEAM = tank["side"][1]
sx0, sy0, sx1, sy1 = tank["shell"]

# The heating coil has no symbol: it is an internal, sized to the vessel it sits
# in, so isa-conventions.md says to draw it as a serpentine in the heating-medium
# colour and keep it below the liquid level. It is the one hand-drawn path here.
# Four passes across most of the shell width, held between the liquid level and
# the agitator blades, then dropped down the side to the condensate nozzle.
CL, CR = 562, 700                       # coil left and right turns
d.pipe("M " + " L ".join(f"{x:g},{y:g}" for x, y in
                         [(sx1, Y_STEAM), (CL, Y_STEAM),
                          (CL, 438), (CR, 438),
                          (CR, 456), (CL, 456),
                          (CL, 474), (CR, 474),
                          (CR, tank["side-lower"][1]),
                          (sx1, tank["side-lower"][1])]),
       d.RUST, arrow=False, width=1.8, internal=True)

# --- process lines -----------------------------------------------------------
d.route(d.edge_port(60, Y_FEED, "right"), tank["top"], d.BLUE)
d.txt(60, Y_FEED - 30, "FEED FROM UPSTREAM", size=11, fill=d.SUB)
d.txt(60, Y_FEED - 14, "18.0 m&#179;/h  |  25 &#176;C", size=9.5, fill=d.SUB)

d.route(tank["bottom"], d.edge_port(EDGE, Y_PROD, "left"), d.BLUE,
        via=[(None, Y_PROD)])
d.txt(EDGE, Y_PROD - 12, "PRODUCT TO DOWNSTREAM", size=10, fill=d.SUB, anchor="end")

d.route(d.edge_port(EDGE, Y_STEAM, "left"), tank["side"], d.RUST)
d.txt(EDGE, Y_STEAM - 34, "STEAM HEADER &#8212; 6 barg", size=10, fill=d.SUB,
      anchor="end")

d.route(tank["side-lower"], d.edge_port(EDGE, Y_COND, "left"), d.RUST,
        via=[(X_TRAP, None), (None, Y_COND)])
d.txt(EDGE, Y_COND - 12, "TO CONDENSATE RETURN", size=10, fill=d.SUB, anchor="end")

# --- valves ------------------------------------------------------------------
tv101 = d.cvalve(1030, Y_STEAM, "TV-101", fail="FC", actuator="above")
# LIC-102 sits low and to the left, so its output reaches this valve from below.
# The actuator goes on that side: an actuator facing the other way forces the
# signal up through the valve body to come back down onto it.
lv102 = d.cvalve(900, Y_PROD, "LV-102", fail="FC", actuator="below")
d.manual_valve(220, Y_FEED, "HV-101")
d.manual_valve(1180, Y_PROD, "HV-102")
d.manual_valve(1330, Y_STEAM, "HV-103")
# The trap is the whole point of the condensate side: without it live steam
# blows through the coil and the return line.
d.steam_trap(X_TRAP, 600, "ST-101", size=26, tag_dx=44)

# --- control loops -----------------------------------------------------------
# Temperature: tank contents to the steam valve. FC, so loss of instrument air
# stops heat input rather than continuing to boil the batch.
tt101 = d.tap(tank["shell"], "left", "TT", "101", y=380)
tic101 = d.bubble(tt101["center"][0], Y_TIC, "TIC", "101", shared=True)
d.loop(tt101["top"], tic101["bottom"])
d.loop(tic101["right"], tv101["signal"], via=[(1030, None)])

# Level: tank level to the outlet valve. FC as well - a failed-open outlet drains
# the tank and uncovers the coil, which is the worse of the two failures here.
lt102 = d.tap(tank["shell"], "left", "LT", "102", y=500)
lic102 = d.bubble(320, 500, "LIC", "102", shared=True)
d.loop(lt102["left"], lic102["right"])
d.loop(lic102["bottom"], lv102["signal"], via=[(None, Y_LIC), (900, None)])

# Indication a plant would fit as a matter of course
d.tap((330, Y_FEED), "up", "FI", "103")
d.tap((420, Y_FEED), "up", "TI", "104")
d.tap((1250, Y_STEAM), "up", "PI", "106")
d.tap((700, Y_PROD), "down", "TI", "105")

# --- sheet furniture ---------------------------------------------------------
d.notes(60, 680, "NOTES", [
    "Coil stays submerged; low level trips steam.",
    "Agitator stops on low level.",
    "Conceptual: no relief, drains or vents.",
])
d.design_basis(700, 940,
               "Design basis: 18.0 m3/h feed | 25 to 78 degC | coil duty 0.9 MW | "
               "1,500 kg/h steam at 6 barg | control valves ~50% open at design")
d.legend([("Process liquid", d.BLUE, False), ("Steam / condensate", d.RUST, False),
          ("DCS / instrument signal", d.SIG, True)], y=966, x=60)
d.revision("Drawing: T101-PID-001  |  Rev A", y=940)

out = sys.argv[1] if len(sys.argv) > 1 else "t-101-agitated-tank.svg"
d.save(out)
print("saved", out)
