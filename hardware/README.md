# Hardware

CAD files for the camera housing and monitor mount, organized **one folder per
part**, with the files named after the folder:

```
hardware/
  CameraHousing_Arducam/
    CameraHousing_Arducam.SLDPRT   (SolidWorks source)
    CameraHousing_Arducam.STL      (print-ready mesh)
    CameraHousing_Arducam.STEP     (neutral format for FreeCAD/Fusion users)
  CameraHousingAssembly_Arducam/
    CameraHousingAssembly_Arducam.SLDASM
  ...
```

## Naming — which camera a part belongs to

Every part and assembly carries its camera as a suffix, `_Arducam` or `_ELP`.
The two modules have different footprints and their own mount bases, so a bare
`MonitorMountBase` stopped being unambiguous the moment both existed.

| | Arducam (shipping) | ELP (evaluated alternative) |
| --- | --- | --- |
| Mock camera | `MockCamera_Arducam` | `MockCamera_ELP` |
| Housing | `CameraHousing_Arducam` | — |
| Mount base | `MonitorMountBase_Arducam`, `MonitorMountBase2_Arducam` | `MonitorMountBase_ELP` |
| Assembly | `CameraHousingAssembly_Arducam` | `CameraHousingAssembly_ELP` |

Renamed 2026-09-07. Before that the Arducam parts carried no suffix and
`MockCamera_ELP` was `ELP_Camera` — worth knowing when reading commits from
before that date. Commits before 2026-09-10 also carry a second housing piece,
`CameraHousing2_Arducam` (`HousingBottom` before the rename); the one-piece
housing replaced it.

`MonitorMountBase2_Arducam` (added 2026-11-28) is an alternative base for a
different monitor, not a replacement: both are current. It is 50.8 × 43.5 ×
32.3mm against the original's 50.8 × 39.4 × 35.6mm, and like the original it is
modelled in inches.

## Rules

Every **part** folder (a `.sldprt` source) must contain all three of:

1. the SolidWorks source file (`.sldprt`)
2. an `.stl` export (ready to slice)
3. a `.step` export (so contributors without SolidWorks can modify the design)

**Assembly** folders (a `.sldasm` source) need only the assembly file. An
assembly is a container of parts rather than something you print as a single
mesh, and each part it references already carries its own exports.

CI enforces this: `python tools/check_hardware.py` runs on every push and
fails if any part folder is incomplete. Run it locally before committing.

Name the files after the folder, and the folder after the part and its camera
(see *Naming* above). When you change a part, re-export **both** the STL and
STEP so they never drift out of sync with the SolidWorks source — the checker
only proves the exports exist, never that they are current.

## Export settings

**STEP: use AP214** (or AP242 if your SolidWorks version offers it — it's the
modern standard that merged AP203 and AP214, and FreeCAD 0.19+ and Fusion both
read it). AP214 preserves colors, materials, and assembly structure, which
plain AP203 does not. Set this once in Tools → Options → Export → STEP.

**STL: binary format, and keep the triangle count sane.** Deviation/angle
tolerance drives file size hard — a very fine export of a simple part can
produce 700k triangles and a 35 MB file. Git stores every revision of a binary
forever, so oversized meshes bloat the repo permanently. Aim for a few MB at
most; use the finest setting only for parts whose printed surface finish
actually depends on it (never for fit-check mockups).

See [../docs/HARDWARE.md](../docs/HARDWARE.md) for the design requirements the
housing must satisfy (photoresistor shroud, filter slot, aiming adjustment).
