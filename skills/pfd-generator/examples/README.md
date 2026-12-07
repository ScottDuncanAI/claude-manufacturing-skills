# Examples

Sample output from the `pfd-generator` skill. Open the SVG in a browser or vector editor — all labels are real `<text>` elements, so tags and notes can be edited directly.

| File | Description |
|---|---|
| `c-201-distillation-column.svg` | Distillation column C-201 with reflux, pressure, level and a reboiler temperature-to-steam cascade. Conceptual, `NOT FOR CONSTRUCTION`. |
| `build_c201.py` | The script that generated it. Run it, edit a band or corridor constant, re-run. |
| `t-101-agitated-tank.svg` | Continuously stirred tank heated by an internal steam coil. Temperature control on the steam, level control on the outlet. |
| `build_t101.py` | The script for it — the shorter of the two, and the better one to read first. |
| `symbol-library.svg` | Contact sheet of all 52 symbols, grouped by category. |

## Regenerating

```bash
python build_c201.py c-201-distillation-column.svg
python ../scripts/check_layout.py c-201-distillation-column.svg
python -c "import sys; sys.path.insert(0,'../scripts'); from pid_lib import render; \
           render('c-201-distillation-column.svg','c-201-distillation-column.png',width=1700)"

python ../scripts/contact_sheet.py symbol-library.svg
```

`build_c201.py` is worth reading before writing your own. It shows the two things
that matter most: every pipe is routed from an anchor the equipment returned,
never from a hand-derived nozzle position, and the elevation bands and corridors
are named constants at the top so "move the steam header down 40" is one edit.

The C-201 sheet has two process-to-process crossings, each drawn as a proper line
jump rather than left ambiguous. T-101 has none.

`build_t101.py` also shows the one thing that is still hand-drawn: a heating coil
is an internal, sized to the vessel it sits in, so it has no symbol. It is drawn
as a serpentine with `pipe(..., internal=True)` — the flag tells the checker the
line is *meant* to be inside that equipment.
