"""Fenix A319 / A320 / A321 variant data: which textures a livery needs, where each one comes from in the
paint kit, which mesh paints it, and the airframe landmarks used to place and retarget designs.

Everything here was read from Fenix's own installed liveries (native MSFS 2024, Dec 2026) and the
paint kit, not guessed. After a Fenix update, re-check texture names against an installed Fenix livery and layer
paths with `psb_overlay.py KIT --list`.

    from variants import variant
    v = variant("A320", "IAE", "SL")
    for t in v.textures: print(t.name, t.part, t.kit_file, t.tile, t.size)
"""
from __future__ import annotations

from dataclasses import dataclass, field

TYPES = ("A319", "A320", "A321")
ENGINES = ("CFM", "IAE")
WINGS = ("SL", "WF")

# required_tags cabin tag (Fenix docs: only valid with the matching base type)
CABINS = {"A319": ("Cabin_A319_SD", "Cabin_A319_HD"),
          "A320": (),
          "A321": ("Cabin_A321_SingleClass", "Cabin_A321_TwoClass")}

# paint-kit FBX per type (file name inside the kit folder); the sharklet mesh is shared
FBX = {"A319": "A319 Fuselage PUBLIC.fbx", "A320": "A320 V2 Fuselage PUBLIC.fbx",
       "A321": "A321 Fuselage PUBLIC.fbx", "Sharklets": "A32X Sharklets PUBLIC.fbx"}

# main fuselage kit: file, number of 8K tiles side by side, base paint layer (group path)
FUSE_KIT = {"A319": ("V2_mainkit_319_8k.psb", 3, "Base"),
            "A320": ("V2_mainkit_320_8k.psb", 3, "Livery/Base"),
            "A321": ("V2_mainkit_321_8k.psb", 4, "albedo 8192/Livery/Base")}

# Kit layers that show as bare metal / grey plates through a dark livery (gotcha 9). Group paths.
# "validated" = checked in the sim on a navy livery; others are candidates until a test livery confirms them.
BARE_METAL = {
    "V2_mainkit_319_8k.psb": dict(validated=True, layers=[
        "albedo 8192/Livery Details/Livery Options/Elevator Area/Elevator Plate",
        "albedo 8192/Livery Details/Livery Options/Elevator Area/Small Elevator Plate",
        "albedo 8192/Details/Metallic Details",
        "albedo 8192/Details/trim plate metallic",
        "albedo 8192/Details/Brushed Metal Trim Plate",
        "albedo 8192/Details/Metal Panels",
        "albedo 8192/Details/Layer 1898 copy",
        "albedo 8192/Details/APU Metal/APU metal albedo",
        "albedo 8192/Details/APU Metal/APU Dirt",
        "albedo 8192/Details/Door Buffers/Layer 1907",
        "albedo 8192/Spoilers/Albedo/Inside Streaks",
    ]),
    "V2_mainkit_320_8k.psb": dict(validated=True, layers=[    # validated on the N320JW test livery
        "Livery Details/Livery Options/Elevator Area/Elevator Plate",
        "Livery Details/Livery Options/Elevator Area/Small Elevator Plate",
        "Details",                                # this kit merges all metal bits into one layer
    ]),
    "V2_mainkit_321_8k.psb": dict(validated=True, layers=[    # validated on the N321JW test livery
        "albedo 8192/Livery Details/Livery Options/Elevator Area/Elevator Plate",
        "albedo 8192/Livery Details/Livery Options/Elevator Area/Small Elevator Plate",
        "albedo 8192/Details/Metallic Details",
        "albedo 8192/Details/V2 Metal Bits",
        "albedo 8192/Details/Metal Panels",
        "albedo 8192/Details/Layer 1898 copy",
        "albedo 8192/Details/Trim Plate Metal Parts/trim plate metallic",
        "albedo 8192/Details/Trim Plate Metal Parts/Brushed Metal Trim Plate",
        "albedo 8192/Details/APU Metal/APU metal albedo",
        "albedo 8192/Details/APU Metal/APU Dirt",
        "albedo 8192/Details/Door Buffers/main doors rear",
        "albedo 8192/Details/Door Buffers/main doors front",
        "albedo 8192/Details/Door Buffers/New Door Buffers",
    ]),
}


@dataclass(frozen=True)
class Texture:
    name: str            # file stem, e.g. "A320_FUSE_1_ALBD" -> A320_FUSE_1_ALBD.PNG.KTX2
    part: str            # mesh part painted by the spec ("FUSE_1", "TAIL", ...) or a flat part ("STABS", "FENCE")
    kit_file: str        # paint-kit PSD/PSB under "Photoshop Files"
    base_layer: str      # group path of the layer the livery paint replaces
    tile: int            # 1-based horizontal tile of the kit canvas
    tiles: int           # number of tiles across the kit canvas
    size: int            # output texture size (square)
    flat: bool = False   # no mesh in the kit: painted with one colour
    mesh_hide: tuple = ()  # kit layers to hide *under the mesh only* (a second overlay; gotcha 26)


@dataclass(frozen=True)
class Landmarks:
    """Kit-FBX metres (y longitudinal, nose negative; z up; +x port). Measured from the kit meshes."""
    nose: float
    tail: float
    cyl_start: float     # constant-section fuselage start / end
    cyl_end: float
    fin_le_root: float   # fin leading edge at z = 3.8
    fin_le_tip: float    # at z = 9.0
    fin_te_tip: float
    wing_le_root: float = -1.45   # wing / engines sit at the same y on all three types
    wing_te_root: float = 4.90
    crown: float = 3.14
    belly: float = -1.00


LANDMARKS = {
    "A319": Landmarks(-11.85, 22.10, -7.71, 13.14, 14.93, 19.18, 21.44),
    "A320": Landmarks(-13.45, 24.23, -9.32, 15.27, 17.07, 21.32, 23.57),
    "A321": Landmarks(-17.74, 26.90, -13.60, 17.94, 19.74, 23.99, 26.25),
}


# Cabin window line, measured from the window holes in each kit's fuselage mesh: leading edge of the first
# cabin window and trailing edge of the last (y), window centre height (z). Pitch 0.535 m, window 0.22 x 0.31 m.
# A spec can use these names instead of a number for a text centre's y (they are never retargeted).
WINDOWS = {
    "A319": {"first_window": -5.82, "last_window": 12.23},
    "A320": {"first_window": -6.90, "last_window": 14.36},
    "A321": {"first_window": -11.71, "last_window": 17.04},
}
WINDOW_Z = 1.69


@dataclass
class Variant:
    type: str
    engine: str
    wing: str
    cabin: str | None
    textures: list = field(default_factory=list)

    @property
    def tags(self):
        return ",".join([self.type, self.engine, self.wing] + ([self.cabin] if self.cabin else []))

    @property
    def landmarks(self):
        return LANDMARKS[self.type]

    @property
    def mesh_parts(self):
        return sorted({t.part for t in self.textures if not t.flat})

    @property
    def flat_parts(self):
        return sorted({t.part for t in self.textures if t.flat})


def variant(type_, engine, wing, cabin=None) -> Variant:
    if type_ not in TYPES or engine not in ENGINES or wing not in WINGS:
        raise ValueError(f"unknown variant {type_}/{engine}/{wing}; types {TYPES}, engines {ENGINES}, wings {WINGS}")
    if cabin and cabin not in CABINS[type_]:
        raise ValueError(f"cabin {cabin!r} is not valid for {type_}; valid: {CABINS[type_] or 'none'}")
    kit, tiles, base = FUSE_KIT[type_]
    tex = [Texture(f"{type_}_FUSE_{i}_ALBD", f"FUSE_{i}", kit, base, i, tiles, 8192,
                   # A321: the flap texture shares FUSE_4 with the tail-cone panels; its opaque base fill
                   # covers them, so under the fuselage mesh the overlay is taken with "Flaps" hidden
                   mesh_hide=("Flaps",) if (type_, i) == ("A321", 4) else ())
           for i in range(1, tiles + 1)]
    tex.append(Texture("A320_TAIL_ALBD", "TAIL", "A320_tail.psb", "Base#0", 1, 1, 8192))
    if engine == "IAE":
        tex.append(Texture("A320_IAE_COWLING_ALBD", "IAE", "A320_IAE_cowling.psd", "Livery/Base", 1, 1, 4096))
    else:
        tex.append(Texture("A320_CFM_COWLING_ALBD", "CFM", "A320_CFM_cowling.psd", "Livery/Base", 1, 1, 4096))
    if wing == "SL":
        tex.append(Texture("A320_SHARKLETS_ALBD", "Sharklets", "A320_Sharklets.psd", "Base", 1, 1, 4096))
    else:
        tex.append(Texture("A320_WINGTIP_FENCE_ALBD", "FENCE", "A320_wingtip_fence.psd", "base", 1, 1, 2048,
                           flat=True))
    tex.append(Texture("A320_STABS_ALBEDO", "STABS", "A320_stabs.psd", "Stab Colour", 1, 1, 2048, flat=True))
    return Variant(type_, engine, wing, cabin, tex)


def retarget_y(y, src: str, dst: str):
    """Map longitudinal stations designed on `src` to the equivalent place on `dst`.

    The A320-family fuselages differ by plugs fore and aft of the wing; nose and tail sections and the
    wing are identical. Piecewise: nose section shifted, forward cylinder stretched, wing unchanged,
    aft cylinder stretched, tail section shifted.
    """
    import numpy as np
    if src == dst:
        return y
    a, b = LANDMARKS[src], LANDMARKS[dst]
    ka = [a.nose, a.cyl_start, a.wing_le_root, a.wing_te_root, a.cyl_end, a.tail]
    kb = [b.nose, b.cyl_start, b.wing_le_root, b.wing_te_root, b.cyl_end, b.tail]
    xs = [ka[0] - 100] + ka + [ka[-1] + 100]          # beyond nose / tail: plain shift
    ys = [kb[0] - 100] + kb + [kb[-1] + 100]
    return np.interp(y, xs, ys)


def canonical_part(mesh_name: str) -> str:
    """Kit FBX object names vary in case between types (A320: 'Fuse_1', 'Tail')."""
    n = mesh_name.strip()
    return {"sharklets": "Sharklets"}.get(n.lower(), n.upper())


if __name__ == "__main__":
    for t in TYPES:
        for e in ENGINES:
            for w in WINGS:
                v = variant(t, e, w, (CABINS[t] or (None,))[0])
                print(f"{t} {e} {w}  tags={v.tags:38s} " + " ".join(x.name for x in v.textures))
