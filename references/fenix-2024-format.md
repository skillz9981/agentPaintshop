# Fenix A320-family livery format (MSFS 2024, native)

What `make_package.py` writes and why. The ground truth is always a Fenix livery installed on the user's own
machine (gotcha 1): when something here disagrees with it, the installed livery wins. Fenix's own option
reference is the "Fenix A32X Livery Configuration" PDF shipped in the paint kit and the "Livery
Configuration Options" page on the FenixSim support hub; check them for options added after this was written.

## Package layout

```
fnx-livery-<id>/                           # any folder name works; this is ours
  manifest.json                            # content_type "LIVERY", total_package_size
  layout.json                              # every file: path, size, date (Windows FILETIME)
  SimObjects/Airplanes/FNX_32X/liveries/<creator>/<id>/
    livery.cfg
    texture/<NAME>.PNG.KTX2                # + <NAME>.PNG.KTX2.json sidecar
    thumbnail/thumbnail.png                # 720x344, opaque
             /thumbnail_button.png         # 830x260, alpha
             /thumbnail_side.png           # 930x340, alpha
```

- One package can hold several liveries (one folder each under `liveries/`).
- `layout.json` and `total_package_size` must match the files on disk after every change (gotcha 5);
  `make_package.py --install` rewrites them in the Community folder.
- Textures a livery doesn't ship (wing, cabin, decals, normal/roughness maps) fall back to Fenix's defaults,
  so a repaint only needs the albedo textures of the parts it paints (`python scripts/variants.py`).
- Thumbnails are optional; without them the sim shows a generic picture. Capture them in the sim (gotcha 16).

## Textures

KTX2, `vkFormat` 133 (BC1 RGBA UNORM), one mip level, no supercompression, sizes 8192 (fuselage, fin),
4096 (cowlings, sharklets), 2048 (stabiliser, fences). The 320-byte header is copied at build time from a
single-level BC1 KTX2 in the user's own Fenix install and patched (gotcha 3); this repo ships no header
bytes. Sidecar: `{"Version":2,"SourceFileDate":<FILETIME>,"Flags":["FL_BITMAP_COMPRESSION"]}`.

Names come from `variants.py` (read from Fenix's own liveries): `<TYPE>_FUSE_<n>_ALBD` (A321 has four),
`A320_TAIL_ALBD`, `A320_IAE_COWLING_ALBD` or `A320_CFM_COWLING_ALBD`, `A320_SHARKLETS_ALBD` or
`A320_WINGTIP_FENCE_ALBD`, `A320_STABS_ALBEDO`, each with the `.PNG.KTX2` suffix.

## livery.cfg

```ini
[SELECTION]
required_tags = "A321,IAE,SL,Cabin_A321_TwoClass"

[GENERAL]
name = "Lumen Air A321 bold tail (example)"

[FLTSIM]
atc_id = "N321LU"
atc_airline = "Lumen"
icao_airline = ""
atc_parking_types = "GATE,RAMP"
atc_parking_codes = ""
fnx_selcal_code = "AB-CD"
...
```

- **`required_tags`** picks the airframe the livery appears on: type `A319|A320|A321`, engine `CFM|IAE`,
  wingtips `SL|WF`, and for the A319/A321 the cabin, `Cabin_A319_SD|Cabin_A319_HD` or
  `Cabin_A321_SingleClass|Cabin_A321_TwoClass` (gotcha 2). The A320 has no cabin tag. Fenix's own liveries
  also repeat the cabin in `fnx_additional_tags`; putting it in `required_tags` is what fixed the wrong
  cabin for N421JW.
- **`atc_id`** is the registration ATC uses and the cockpit registration plate shows. The painted
  registration on the fuselage is part of the textures (gotcha 13).
- **`atc_airline`** is the ATC callsign. Fenix also uses it to choose the cabin announcement set.
- Everything prefixed `fnx_` is a Fenix option; anything left out takes Fenix's default. The spec's `[fnx]`
  table is written as-is.

### Fenix options

Values as Fenix documents them; the default is marked *. Fenix's own liveries are good examples of
realistic combinations for an operator.

| option | what it sets | values |
|---|---|---|
| `fnx_selcal_code` | SELCAL code on the cockpit panel | e.g. `"AB-CD"` |
| `fnx_registration_panel_enabled` | registration/SELCAL plate in the cockpit | 0 hidden, 1* shown |
| `fnx_baro_unit` | default baro unit | 0* hPa, 1 inHg |
| `fnx_weight_unit` | default weight unit | 0* kg, 1 lb |
| `fnx_takeoff_shift_unit` | take-off shift unit | 0* m, 1 ft |
| `fnx_default_acceleration_altitude_ft` | default acceleration altitude | 0 +1000 ft, 1* +1500 ft |
| `fnx_brake_fans_enabled` | brake fans and their button | 0, 1* |
| `fnx_hubcaps_enabled` | brake-fan hubcaps (needs brake fans) | 0*, 1 |
| `fnx_bulk_cargo_enabled` | bulk cargo door | 0, 1* |
| `fnx_cargo_heat_enabled` | CARGO HEAT panel | 0, 1* |
| `fnx_dcdu_enabled` | DCDUs | 0, 1* |
| `fnx_ddrmi_enabled` | DDRMI | 0, 1* |
| `fnx_standby_type` | standby instruments | 0* ISIS, 1 three analogue |
| `fnx_isis_type` | ISIS style (new is forced with sharklets) | 0* old, 1 new |
| `fnx_metric_standby_enabled` | metric analogue standby | 0*, 1 |
| `fnx_efb_mount_type` | EFB mount | 0* window, 1 frame |
| `fnx_front_window_type` | front cabin window | 0* window, 1 plug, 2 rimless plug |
| `fnx_rear_window_type` | rear cabin window | 0*, 1 |
| `fnx_overwing_exit_type` | over-wing exits | 0* single, 1 double |
| `fnx_wifi_antenna_type` | Wi-Fi/satcom antenna | 0* none, 1 European, 2 American |
| `fnx_wingbox_type` | wingbox | 0 old, 1* modern |
| `fnx_electric_hydraulic_pump_type` | electric hydraulic pump maker (sound) | 0* Vickers, 1 Parker |
| `fnx_ice_detection_enabled` | ice detection system | 0, 1* |
| `fnx_tpis_enabled` | tyre pressure indication | 0, 1* |
| `fnx_msn` | manufacturer serial number | number, 0* unset |
| `fnx_act_count` | A321: additional centre tanks | 0*, 1, 2 |
| `fnx_noise_package_enabled` | A321 CFM: nacelle noise chevrons | 0*, 1 |
| `fnx_window_plug_list` / `fnx_window_plug_type` | A321: plugged cabin windows (e.g. `"1L, 29R"`) and the plug style | list; 0* window, 1 plug, 2 rimless |
| `fnx_cabin_ready_type` | cabin-ready signal | 0* memo, 1 call only, 2 hybrid |
| `fnx_gpws<N>` (`2500` … `5`) | GPWS altitude callouts on/off | 0/1 each |
| `fnx_acp_type`, `fnx_adirs_type` | audio control panel / ADIRS variant | seen as 0 or 1 in Fenix liveries |
| `fnx_custom_models`, `fnx_additional_tags` | cabin models and extra tags Fenix's liveries load | copy from a Fenix livery of the same cabin |

Keys Fenix writes for its own downloadable liveries (`fnx_livery_id`, `fnx_version_id`,
`fnx_version_file_hash`) belong to Fenix's livery manager; leave them out of custom liveries.

## manifest.json

`content_type` `"LIVERY"`, `title`, `creator`, `manufacturer` `"Airbus"`, `package_version`,
`minimum_game_version`, `builder` `"Microsoft Flight Simulator 2024"`, and `total_package_size` as a
20-digit zero-padded string. `make_package.py` fills these from the spec.
