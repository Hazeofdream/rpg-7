# RPG-7 for SPT 4.1

An unofficial SPT 4.1 port of **Choccy's RPG-7 (1.1.4, SPT 3.10)**. All models, textures and bundles are Choccy's original work, used under CC-BY 3.0.

## Requirements
- SPT 4.1.x
- WTT-CommonLib 3.0.6+ (server and client)

Arys-CustomAssetImporter is no longer needed.

## Install
Extract the zip into the game root. It goes to `SPT_Runtime/user/mods/ChoccyRPG7`.

## What changed from 1.1.4
- The server mod is rewritten in C#. Items, the Prapor assort, the weapon preset, inventory slots and Reserve loose loot are now WTT-ServerCommonLib JSON in `db/`.
- The PG-7VL uses the vanilla `spg_explosion` effect, the same one the 1.1.4 release used. The custom `rpg_explosion` particle depended on Arys-CustomAssetImporter and is no longer loaded.
- Reserve loose-loot spawnpoints now set `Root` to the root item's id.
- The bundles are re-linked to the current EFT (Unity 2022) vanilla bundles; see below.

## Bundle re-link
The original bundles point at pre-1.0 EFT vanilla bundles (shaders, cubemaps, hands animations, weapon audio, muzzle effects). Those were rebuilt with new CAB names and pathIDs, which left the materials magenta and the prefab's vanilla references dangling. `tools/bundle-patch/patch_rpg7.py` rewrites those references in place:
- Shader: `Reflect-BumpSpecSMap` (`p0/Reflective/Bumped Specular SMap`). The materials' property set is identical to vanilla.
- Reflection cubemap: `patron_cubemap_metall`. This is an approximation.
- Hand animation clips: matched exactly by animator state name against the vanilla FN GL40, RShG-2 and M32.
- Muzzle, smoke, heat-haze and blend-option fields: taken from the vanilla GL40/M32 (BlendOptions from the RShG-2).
- Handling sounds: matched by clip family (hand grip, mag pouch in/out, switcher, spin), following vanilla conventions. The single-clip events are best matches.

`bundles/rpg7/` holds Choccy's **unmodified** bundles. The build patches them:
- `tools/bundle-patch/mapping.json`: the old→new reference table, one note per entry.
- `apply_rpg7.py`: runs during `dotnet build`, writing to `obj/patched-bundles/`. It needs Python 3 (standard library only) on PATH, or `-p:PythonExe=<path>`. The game install is not needed.
- `map_rpg7.py`: regenerates `mapping.json` from the game install. Only rerun it if an EFT update rebuilds the vanilla bundles again:
  `python tools/bundle-patch/map_rpg7.py bundles/rpg7 "<game>/EscapeFromTarkov_Data/StreamingAssets/Windows"`

## Config
`config.json` sets `ExplosionMin` and `ExplosionMax`, the PG-7VL's min/max explosion distance.

## Build
Run `dotnet build -c Release`. It stages `../dist/` and writes `../ChoccyRPG7-<version>.zip`. Add `-p:DeployToGame=true` to also copy the mod into `$(SPTPath)`.
