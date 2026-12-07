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

## Public verification

```sh
python3 -B -m unittest discover -s tests -v
PYTHONPATH=. xvfb-run -a -s '-screen 0 1280x800x24' \
  python3 -B tests/desktop_walkthrough.py --out /tmp/seamgrade-proof
```

The second command requires Tk, Xvfb and `xauth`. It exercises the Tk controls, substitutes only the file picker responses, and writes a versioned project and full-scale SVG to the requested directory.

## Production workroom

Open **Workroom** from the main toolbar. Its review-size selector is independent of the pattern editor. Tape checks use the existing graded sewing geometry, and wearer comparison uses measured body dimensions against an explicit ease range. Machine-operation estimates use the actual edge and paired seam lengths.

The fabric marker fits whole physical cutting contours with conservative clearance boxes. Each roll includes its selvage and end reserves. Inspect the listed shortages before exporting a true-scale marker. The printer drawer uses actual millimetres, overlap and matching registration crosses. It can export a single printable SVG tile, a joining index, or a complete browser-printable deck. Print at actual size and confirm the physical scale before cutting.

Fabric conditioning compares measured swatches, the fabric envelope and the current marker. Wardrobe kits allocate identified cut copies to due dates and sizes. Reusable strips use unoccupied rectangles from the marker after clearance. Workroom inputs can be stored separately and reopened. They never edit the baseline seam geometry.
