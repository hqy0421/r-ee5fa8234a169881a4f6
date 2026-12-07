# SeamGrade

SeamGrade is a desktop pattern workbench for a stage costume fitting. The included Lantern Jacket is a fictional three-piece workshop sample. All source measurements, cut contours and export dimensions are in millimetres.

## Start

Use Python 3.11 or later with Tcl/Tk 8.6. A desktop session needs a display. On Debian install `python3-tk`. The application uses the Python standard library.

```sh
python3 -B -m seamgrade
```

1. Open the supplied jacket at M. Select **Jacket side** and move the walk slider to see the same sewn distance from each paired start. The back edge runs in the reverse direction. The station table compares both waist and lower-ease marks.
2. Switch to L. The curved jacket-side pair needs review. Select **Jacket back** and **side-curve**. Change its ΔX from −48 to 0 and apply. Both side seams now walk to the same length and the two notch positions agree. S still keeps its own grade.
3. Choose **Save as…** for the edited project and **Export SVG…** for the current size. Open the saved project and select L again to continue the fitting.

The editable points include vertices and quadratic control points. Click handles on the active piece or pick a point from the list. M starts as the base, so its edit fields contain absolute coordinates. The fields for S and L contain independent offsets from the base. M edits shift the shared origin used by both non-base sizes. Pairing edits apply across all sizes. To pair a different edge, choose the sides, choose whether to reverse the second edge, set the tolerance in millimetres and apply. The tolerance applies to absolute seam length difference and each matched mark's distance difference.

The solid export line is the cutting contour, the dashed line is the sewing outline and short rust strokes indicate notches. The SVG has a 100 mm scale reference. Print at 100% on a device capable of the full sheet and measure the reference before tracing fabric. Review findings stay visible on trial sheets. Invalid cut contours block export. Allowances use mitered offsets of sampled curves and may reject geometries with a collapsed edge, crossing or an excessively sharp corner. The project format is versioned JSON with a point table, closed edge ring, notch stations, size offsets and seam pairs.

## Merge old-board field measurements

Old board coordinates are copied in arbitrary row order, and a name used for a ring vertex can be the same transcription as the name of a quadratic curve handle at a completely different position. **Merge old-board…** (toolbar) imports one existing size's measured sheet and corresponds every row to a canonical point by physical identity rather than row order or naive name equality.

The matcher in `seamgrade/grade/old_board.py` uses, in order:

1. exact canonical names and compact aliases (including Chinese names such as `侧曲线`/`侧缝柄`), checked against the row's recorded kind (`vertex`/`control`, or Chinese `顶点`/`曲线柄`);
2. edge/feature names shared by an edge's two endpoints and its handle (for example `side` on the back side seam), disambiguated by the recorded role and nearest resolved position;
3. geometry against the resolved target-size shape, with a 15 mm search radius and a 5 mm runner-up margin;
4. a same-name position override: if a row named after a handle sits within 5 mm of a *different* canonical point while far from its namesake, the coordinate is claimed by that physical point (`name-geometry`).

A merge is atomic for the single size named by the sheet (or passed with `--size`): if any row is ambiguous between two points, if a geometry match is too far or too close a tie, if a piece is unknown, or if duplicate readings of one identity disagree by more than 1 mm, **the size tier is returned untouched** and the report lists every item to re-measure with its piece/point/row, candidate distances or all conflicting readings. On success every value is written through `Project.edit_point` — absolute coordinates for the base size, base-relative deltas for S/L — so the ordinary point fields/Apply, the seam walk and station table, the Workroom tape checks and the exported true-scale SVG all resolve the merged shape automatically. Other sizes are never touched.

Sheet format (JSON; CSV/TSV/TXT with a header also accepted). Keys are case/separator-insensitive and several aliases are recognised:

```json
{
  "kind": "seamgrade-old-board",
  "size": "L",
  "pieces": [
    { "piece": "back", "records": [
      { "label": "side", "role": "control", "x": -26, "y": 87 },
      { "label": "side", "role": "vertex",  "x": 0, "y": 174 },
      { "label": "side", "role": "vertex",  "x": 0, "y": 0 }
    ] }
  ]
}
```

Rows may also be flat (`{"points":[{"piece":...,"name":...,"x":...,"y":...}]}`), a bare row list, arrays `[label, x, y]` / `[label, x, y, role]`, or use `name`/`label`/`point`, `role`/`kind`/`type`, `piece`/`piece_id`/`裁片` and Chinese headers. Numeric strings are coerced. A representative messy L sheet is shipped at `seamgrade/samples/old-board-L.json`: its shuffled back rows encode the README's known L correction (the back `side-curve` handle moves from the shipped ΔX −48 to the measured −26 mm absolute, i.e. Δ `(0, 7)`), after which the body-side walk is exact again.

Use the toolbar button and read the non-modal Chinese report window (✓ mappings with row/method/distance/stored value, or numbered `[无法确定身份]` / `[实测相互冲突]` / `[裁片不存在]` re-check items). The same flow is available headlessly:

```sh
python3 -B -m seamgrade.grade.old_board seamgrade/samples/lantern.json \
  seamgrade/samples/old-board-L.json --out /tmp/merged-L.json --report /tmp/merge-report.txt
# exit 0 = merged; exit 2 = blocked with re-check items on stdout; exit 1 = bad file/arguments
```

The engine API is `merge_old_board(project, raw, size=...)`, `merge_old_board_file(project, path, size=...)`, `parse_board`, `load_board` and `correspond`; `MergeResult.report()` renders the Chinese report and `MergeResult.to_dict()` gives machine-readable mappings/rechecks.

## Public verification

```sh
python3 -B -m unittest discover -s tests -v
PYTHONPATH=. xvfb-run -a -s '-screen 0 1280x800x24' \
  python3 -B tests/desktop_walkthrough.py --out /tmp/seamgrade-proof
PYTHONPATH=. xvfb-run -a -s '-screen 0 1280x800x24' \
  python3 -B tests/old_board_walkthrough.py --out /tmp/old-board-proof
```

The first walkthrough requires Tk, Xvfb and `xauth`. It exercises the Tk controls, substitutes only the file picker responses, and writes a versioned project and full-scale SVG to the requested directory. The old-board walkthrough drives the **Merge old-board…** button, asserts the L identity merge makes the walk `Fits` and the SVG contain `Q -26,87 0,0`, continues editing the merged L through the Apply fields, and then verifies that a conflicting sheet blocks atomically with a re-measure report. `tests/test_old_board.py` covers identity tiers, the same-name vertex/handle collision, conflict/ambiguity/unknown-piece blockers, CSV and CLI paths, base-vs-delta storage, downstream walk/tape/SVG/save-reopen behaviour and isolation of the other sizes.

## Production workroom

Open **Workroom** from the main toolbar. Its review-size selector is independent of the pattern editor. Tape checks use the existing graded sewing geometry, and wearer comparison uses measured body dimensions against an explicit ease range. Machine-operation estimates use the actual edge and paired seam lengths.

The fabric marker fits whole physical cutting contours with conservative clearance boxes. Each roll includes its selvage and end reserves. Inspect the listed shortages before exporting a true-scale marker. The printer drawer uses actual millimetres, overlap and matching registration crosses. It can export a single printable SVG tile, a joining index, or a complete browser-printable deck. Print at actual size and confirm the physical scale before cutting.

Fabric conditioning compares measured swatches, the fabric envelope and the current marker. Wardrobe kits allocate identified cut copies to due dates and sizes. Reusable strips use unoccupied rectangles from the marker after clearance. Workroom inputs can be stored separately and reopened. They never edit the baseline seam geometry.
