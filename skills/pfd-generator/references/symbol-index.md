# Symbol index

Selection guide only. Coordinates and anchor names live in
`assets/symbols/manifest.json`; do not duplicate them here. Ids are paths under
`assets/symbols/`, without the extension.

Load with `scripts/symbols.py`. Never hand-draw a symbol in the build script.
`python symbols.py` prints every id with its anchors and frame size.

Connect symbols with `d.route(a, b)` and `d.loop(a, b)`, never by writing a path.
Each port knows the direction it faces, so the router leaves and arrives on the
correct side of the equipment.

```python
d.cvalve(500, 400, "TV-101", fail="FC")                     # the common ones
d.symbol("equipment/reboiler-kettle", box=(600, 500, 850, 690))
d.symbol("valves/relief-psv", anchor="inlet", anchor_at=(720, 260))
d.inline("fittings/strainer", 430, 700)
```

Symbols are fixed aspect ratio: `box=` fits and centres, it does not stretch.
`anchor=` is the one to use when a symbol hangs off something else, because it
lands the named connection exactly on the point you give it.

## Instruments (`instruments/`)

Balloons carry no text — the tag is drawn on the sheet so it stays editable.
Reach them through `d.bubble(...)` rather than by id.

| id | reach for it when |
|---|---|
| `bubble-field` | field mounted, not normally accessible to the operator |
| `bubble-panel` | primary location, operator accessible at a panel |
| `bubble-dcs` | shared display and control — the ordinary DCS point |
| `bubble-plc` | logic solver: interlocks, permissives, trips |
| `thermowell` | any temperature element in pressurised or corrosive service, so it can be pulled without breaking containment |
| `rotameter` | local variable-area flow indication; vertical, upward flow only |
| `pressure-gauge` | local dial with no signal leaving it — otherwise use a field balloon tagged PI |

## Valve bodies (`valves/bodies/`)

A body is never drawn alone. Every valve on a sheet is a body plus an actuator,
stacked with `compose(body, actuator, ...)` — which is what `cvalve()` and
`manual_valve()` do for you.

| id | reach for it when |
|---|---|
| `gate` | on/off isolation, the default block valve |
| `globe` | throttling, and the default body under a control valve |
| `ball` | quarter turn, full bore, tight shutoff, low pressure drop |
| `butterfly` | large line, low pressure drop, cooling water and vapour |
| `plug` | slurry or fouling service where a ball would seize |
| `diaphragm` | clean, corrosive, or sterile; no packing to leak |
| `three-way` | diverting or mixing; label the common port |

## Actuators (`valves/actuators/`)

| id | reach for it when | fail position |
|---|---|---|
| `handwheel` | manual rising stem | not applicable |
| `lever` | manual quarter turn (ball, butterfly, plug) | not applicable |
| `diaphragm` | the default control valve actuator | FC / FO |
| `piston` | high thrust, high dP, or fast stroke | FC / FO |
| `motor` | MOV; slow, holds position on power loss | FL |
| `solenoid` | two position trip or vent, or the trip element on an air line | FC typically |

Common pairings: `globe + diaphragm` is the ordinary control valve. `gate + handwheel`
is the ordinary block valve. `ball + lever` is the ordinary manual quarter turn.
`butterfly + motor` is a large MOV. Anything else is legal but worth a note saying why.

## Valves that take no actuator (`valves/`)

| id | notes |
|---|---|
| `check` | self acting; flow left to right, mirror about the body centre to reverse |
| `relief-psv` | bottom inlet, side outlet. Vertical — place with `anchor="inlet"`, not `inline()` |
| `rupture-disc` | non-reclosing; the bowed disc faces the process side, so orientation carries meaning |
| `regulator-self-contained` | senses the process directly. No balloon, no signal, no fail position. Use a control valve and a controller instead whenever the setpoint must be operable |

## Rotating equipment (`equipment/`)

| id | notes |
|---|---|
| `pump-centrifugal` | suction on the centreline, discharge from the top |
| `pump-positive-displacement` | fixed volume per revolution, so it needs a relief path back to suction. Never draw a throttling valve on its discharge — control on speed or recycle |
| `compressor-centrifugal` | tapered casing with the driver on the wide end; suction top near the wide end, discharge bottom near the narrow one. Needs an anti-surge recycle through a cooler and a suction knockout drum, or the scheme is incomplete |
| `blower-fan` | low pressure rise, high volume: combustion air, ventilation, conveying |

## Heat transfer (`equipment/`)

| id | notes |
|---|---|
| `exchanger-shell-tube` | U-tube bundle, drawn countercurrent. **This is also your condenser** — a condenser is a service, not an equipment type, so it is a shell-and-tube, a plate, or an air cooler, and the tag says which service it is doing |
| `exchanger-plate` | close temperature approach in a small footprint. Not for fouling or solids service |
| `air-cooler` | no cooling water; duty falls away on a hot day, so state the design ambient |
| `reboiler-kettle` | weir keeps the bundle submerged. An inlet or level below the top of the tubes is a dry bundle |
| `fired-heater` | process coil in an open flame. Low flow is the hazard — it needs a trip per pass, not just an alarm |

## Vessels, tanks and columns (`equipment/`)

| id | notes |
|---|---|
| `vessel-vertical` | 2:1 elliptical heads; nozzles land on straight shell only |
| `vessel-horizontal` | separator, reflux drum, knockout pot. Level connections on a head or a bridle |
| `tank-agitated` | carries a liquid level anchor; respect it when placing inlets |
| `tank-atmospheric` | cone roof, vented. Holds almost no pressure or vacuum — the vent is a safety device, not a detail |
| `column-trayed` | tray count is symbolic; state the real count in a note |
| `column-packed` | lower pressure drop, the vacuum column choice. A bed drawn without a distributor is the commonest error on it |
| `reactor-jacketed` | the jacket is a second pressure envelope with its own relief requirement |

## Separation, solids and disposal (`equipment/`)

| id | notes |
|---|---|
| `filter` | a planned blockage: needs differential pressure indication and a way to change over or clean |
| `centrifuge` | three streams, not two — feed, centrate, and cake |
| `cyclone` | tangential inlet is what makes it work. The solids leg must be sealed against gas short-circuiting up it |
| `clarifier` | gravity settling with a rake. Three streams — feed, clarified overflow, sludge underflow. Show where the sludge goes |
| `ejector` | steam jet vacuum. Motive, suction and a combined discharge; label the motive pressure, since the ejector is sized on it. Draw each stage of a multi-stage set |
| `flare-elevated` | elevated flare stack with smokeless steam and a pilot. All three connections are load-bearing: no pilot and it goes out, no steam and it smokes. The flare header must never be blocked in — no isolation valve on it, ever. Knockout drum and liquid seal are separate items upstream |

## Fittings (`fittings/`)

All sit on the process line at y=32 in their own frame, so `d.inline(id, cx, cy)`
centres them correctly.

| id | notes |
|---|---|
| `reducer-concentric` | centrelines coincide; the default for vertical runs and gas |
| `reducer-eccentric` | flat on bottom, so the two anchors sit at **different elevations** — that offset is the point. Use it on a pump suction so vapour cannot collect |
| `strainer` | upstream of every pump, control valve and flowmeter that weld slag would ruin |
| `steam-trap` | on the condensate side of every steam-heated exchanger, jacket and tracer. Steam into equipment with no trap is an open loop |
| `spectacle-blind` | positive isolation for a permit. A closed valve is not the same thing |
| `restriction-orifice` | drops pressure or limits flow, and is a real fitting on the line. Not a measuring element — a flow measurement is a transmitter balloon led off the line, with no primary-element symbol drawn |

## Choosing between an equipment type and a service

The library gives a symbol its own entry when the **geometry** differs, not when
only the service does. A kettle reboiler is a separate symbol because the shell
really is a different shape — enlarged vapour space, weir, submerged bundle. A
condenser is not, because a condenser is a shell-and-tube, a plate exchanger or
an air cooler doing a condensing duty; the tag and the stream labels carry that.

Same test for anything you are tempted to add: if you would draw it the same way,
it is a service and belongs in the tag.

## Not yet drawn

Off-page connector, sight glass, needle valve, dryer, conveyor, rotary valve,
agitator as a standalone symbol, and the remaining vessel internals.
If a drawing needs one of these, use the nearest symbol and say in the response
that it stands in — do not hand-draw a replacement.
