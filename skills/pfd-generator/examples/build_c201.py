"""Build the C-201 depropanizer example.

    python build_c201.py c-201-distillation-column.svg

Nothing here positions a pipe end by hand. Every line is d.route() between two
declared ports, and every controller output is d.loop() onto the valve's own
signal port, so ends land on nozzles and arrows land on actuators by
construction. `via` pins a run to a planned band or corridor; the bands and
corridors are the named constants below.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from pid_lib import PID  # noqa: E402

W, H = 1700, 1360
EDGE = 1600          # where a line terminating off-sheet stops

# Elevation bands (horizontal runs) -------------------------------------------
Y_VAPOUR = 118       # column overhead to condenser
Y_REFLUX = 178       # pump discharge back over the column to the reflux nozzle
Y_CW_SUP = 222       # cooling water supply
Y_CW_RET = 268       # cooling water return
Y_DIST = 640         # distillate off the pump discharge
Y_FEED = 548         # feed into the column
Y_RBRET = 690        # reboiler vapour back to the column
Y_SUCT = 820         # drum draw-off to pump suction
Y_CASCADE = 860      # cascade setpoint, master to slave
# Steam runs in at the reboiler's own nozzle elevation and condensate leaves
# just below it, so the two run parallel instead of one crossing the other on
# the way to the same sheet edge.
Y_STEAM = None       # set from the reboiler's own nozzle once it is placed
Y_XFER = 1128        # column bottoms to the reboiler
Y_COND = 1188        # condensate return
Y_PROD = 1244        # reboiler bottoms to storage

# Corridors (vertical runs) ---------------------------------------------------
X_REFDROP = 150      # reflux drop into the column
X_PUMP = 980         # pump suction
X_CONDDROP = 1080    # reboiler condensate drop
X_TEE = 1090         # pump discharge riser, clear of the drum and condenser

d = PID(W, H)
d.title("C-201 DEPROPANIZER",
        "Overhead condensing | Reflux flow control | Reboiler temperature-to-steam cascade")

# --- equipment ---------------------------------------------------------------
# The condenser and reboiler are mirrored so their nozzles face the way the lines
# run: the condenser's channel head toward the sheet edge for cooling water, the
# reboiler's steam and condensate connections away from the bottoms transfer.
col = d.symbol("equipment/column-trayed", box=(240, 250, 470, 780), gid="C-201")
con = d.symbol("equipment/exchanger-shell-tube", box=(1150, 170, 1340, 317),
               mirror="h", gid="E-201")
drum = d.symbol("equipment/vessel-horizontal", box=(1130, 420, 1410, 580), gid="V-201")
# Mirrored so the suction faces the drum on its right. Unmirrored, the draw-off
# would have to wrap around the pump and arrive on its far side.
pump = d.pump(X_PUMP, Y_SUCT, mirror="h", gid="P-201")
reb = d.symbol("equipment/reboiler-kettle", box=(600, 880, 830, 1058),
               mirror="h", gid="E-202")
# Take the steam band from the nozzle rather than restating it, so the run stays
# level with its own connection if the symbol is ever redrawn.
Y_STEAM = reb["steam-in"][1]

# Tags place themselves a standard TAG_OFFSET from the equipment body. Choose a
# side that is clear; never nudge the distance.
# Sides chosen so nothing sits on a line: the column's bottoms nozzle runs down
# its centreline, and the condenser's overhead riser runs down its own.
d.equip_tag("C-201", service="DISTILLATION COLUMN", detail="30 trays | feed tray 12",
            of=col, side="right")
d.equip_tag("E-201", service="OVERHEAD CONDENSER", of=con, side="right", along=70)
d.equip_tag("V-201", service="REFLUX DRUM", of=drum, side="below")
d.equip_tag("P-201", service="REFLUX PUMP", of=pump, side="below")
# Centred between the two bottom nozzle stubs rather than on one of them.
d.equip_tag("E-202", service="KETTLE REBOILER", of=reb, side="below", along=-15)

# --- process lines -----------------------------------------------------------
d.route(col["overhead"], con["shell-in"], d.GREEN, via=[(None, Y_VAPOUR)])
d.txt(700, Y_VAPOUR - 12, "OVERHEAD VAPOUR", size=11, fill=d.SUB)

d.route(con["shell-out"], drum["top"], d.BLUE)

d.route(d.edge_port(EDGE, Y_CW_SUP, "left"), con["tube-in"], d.CYAN)
d.txt(EDGE, Y_CW_SUP - 12, "COOLING WATER SUPPLY", size=10, fill=d.SUB, anchor="end")
d.route(con["tube-out"], d.edge_port(EDGE, Y_CW_RET, "left"), d.CYAN)
d.txt(EDGE, Y_CW_RET - 12, "COOLING WATER RETURN", size=10, fill=d.SUB, anchor="end")

# One draw-off leaves the drum. Reflux and product split on the pump DISCHARGE -
# two separate vessel nozzles would imply two independent liquid outlets.
d.route(drum["bottom"], pump["suction"], d.BLUE, via=[(None, Y_SUCT)])

d.route(pump["discharge"], col["reflux"], d.BLUE,
        via=[(X_TEE, None), (None, Y_REFLUX), (X_REFDROP, None), (None, 372)],
        jumps=[(col["overhead"][0], Y_REFLUX)])
d.txt(300, Y_REFLUX - 14, "REFLUX", size=11, fill=d.SUB, anchor="middle")

# Product tees off that same discharge riser, which already runs through
# Y_DIST - so no second vessel nozzle and no second riser.
d.route(d.port(X_TEE, Y_DIST, "right"), d.edge_port(EDGE, Y_DIST, "left"), d.BLUE,
        jumps=[(drum["bottom"][0], Y_DIST)])
d.txt(EDGE, Y_DIST - 12, "DISTILLATE TO PRODUCT STORAGE", size=10, fill=d.SUB,
      anchor="end")

d.route(d.edge_port(60, Y_FEED, "right"), col["feed"], d.RUST)
d.txt(60, Y_FEED + 30, "FEED FROM UPSTREAM", size=11, fill=d.SUB)
d.txt(60, Y_FEED + 46, "42.0 m&#179;/h  |  62 &#176;C", size=9.5, fill=d.SUB)
d.txt(60, Y_FEED + 60, "bubble point", size=9.5, fill=d.SUB)

d.route(reb["vapour-out"], col["reboiler-return"], d.GREEN, via=[(None, Y_RBRET)])
d.route(col["bottoms"], reb["feed"], d.BLUE, via=[(None, Y_XFER)],
        jumps=[(reb["bottoms"][0], Y_XFER)])

d.route(d.edge_port(EDGE, Y_STEAM, "left"), reb["steam-in"], d.RUST)
d.txt(EDGE, Y_STEAM - 12, "STEAM HEADER &#8212; 10 barg", size=10, fill=d.SUB,
      anchor="end")

d.route(reb["condensate-out"], d.edge_port(EDGE, Y_COND, "left"), d.RUST,
        via=[(X_CONDDROP, None), (None, Y_COND)])
d.txt(EDGE, Y_COND - 12, "TO CONDENSATE RETURN", size=10, fill=d.SUB, anchor="end")

d.route(reb["bottoms"], d.edge_port(EDGE, Y_PROD, "left"), d.BLUE,
        via=[(None, Y_PROD)])
d.txt(EDGE, Y_PROD - 12, "BOTTOMS TO STORAGE", size=10, fill=d.SUB, anchor="end")

# --- control loops -----------------------------------------------------------
# Reflux flow control. No primary-element symbol: the transmitter is led off the
# line, which is how a conceptual sheet shows a flow measurement.
fv203 = d.cvalve(620, Y_REFLUX, "FV-203", fail="FC", actuator="below", tag_dx=62)
ft203 = d.tap((760, Y_REFLUX), "down", "FT", "203")
fic203 = d.bubble(900, ft203["center"][1], "FIC", "203", shared=True)
d.loop(ft203["right"], fic203["left"])
d.loop(fic203["bottom"], fv203["signal"], via=[(None, 380), (620, None)])

# Column pressure held by condenser duty
pt201 = d.tap((940, Y_VAPOUR), "up", "PT", "201")
pic201 = d.bubble(1090, pt201["center"][1], "PIC", "201", shared=True)
d.loop(pt201["right"], pic201["left"])
pv201 = d.cvalve(1400, Y_CW_SUP, "PV-201", fail="FO", actuator="above")
d.loop(pic201["right"], pv201["signal"], via=[(1400, None)])
d.txt(1090, 108, "PRESSURE CONTROL BY CONDENSER DUTY", size=9, fill=d.SUB,
      anchor="middle")

# Reflux drum level to distillate
lt202 = d.tap(drum["shell"], "left", "LT", "202", y=500)
lic202 = d.bubble(lt202["center"][0], 380, "LIC", "202", shared=True)
d.loop(lt202["top"], lic202["bottom"])
lv202 = d.cvalve(1400, Y_DIST, "LV-202", fail="FC", actuator="above")
d.loop(lic202["right"], lv202["signal"], via=[(1400, None)])

# Reboiler temperature cascaded to steam flow
tt205 = d.tap(col["shell"], "left", "TT", "205", y=660)
tic205 = d.bubble(tt205["center"][0], Y_CASCADE, "TIC", "205", shared=True)
d.loop(tt205["bottom"], tic205["top"])
fic206 = d.bubble(1180, Y_CASCADE, "FIC", "206", shared=True)
d.loop(tic205["right"], fic206["left"])
d.txt(480, Y_CASCADE - 14, "CASCADE SP", size=9, fill=d.SUB, anchor="middle")
fv206 = d.cvalve(1180, Y_STEAM, "FV-206", fail="FC", actuator="above")
d.loop(fic206["bottom"], fv206["signal"])
ft206 = d.tap((1390, Y_STEAM), "down", "FT", "206")
d.loop(ft206["right"], fic206["right"], via=[(1470, None), (None, Y_CASCADE)])

# Reboiler level to bottoms product
lt204 = d.tap(reb["shell"], "left", "LT", "204", y=990)
lic204 = d.bubble(lt204["center"][0], 1090, "LIC", "204", shared=True)
d.loop(lt204["bottom"], lic204["top"])
lv204 = d.cvalve(1300, Y_PROD, "LV-204", fail="FC", actuator="above")
d.loop(lic204["right"], lv204["signal"], via=[(1300, None)])

# Indicators
fi207 = d.tap((110, Y_FEED), "up", "FI", "207")
ti207 = d.tap((196, Y_FEED), "up", "TI", "207")
fi202 = d.tap((1500, Y_DIST), "down", "FI", "202")
ti208 = d.tap((430, Y_XFER), "down", "TI", "208")

# Stepped just clear of the condensate drop the trap sits on, no further.
d.steam_trap(X_CONDDROP, 1120, "ST-201", size=24, tag_dx=40)

# --- sheet furniture ---------------------------------------------------------
d.design_basis(700, 1306,
               "Design basis: 42.0 m3/h feed | reflux ratio 1.8 | E-201 4.6 MW | "
               "E-202 5.1 MW, 8,400 kg/h steam | control valves ~50% open at design")
d.legend([("Process liquid", d.BLUE, False), ("Process vapour", d.GREEN, False),
          ("Steam / condensate", d.RUST, False), ("Cooling water", d.CYAN, False),
          ("DCS / instrument signal", d.SIG, True)], y=1332, x=60)
d.revision("Drawing: C201-PID-001  |  Rev E", y=1306)

out = sys.argv[1] if len(sys.argv) > 1 else "c-201-distillation-column.svg"
d.save(out)
print("saved", out)
