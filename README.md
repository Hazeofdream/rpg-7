# RPG-7 for SPT 5.0

An unofficial SPT 5.0 port of **Choccy's RPG-7 (1.1.4, SPT 3.10)**. All models, textures and bundles are Choccy's original work, used under CC-BY 3.0.

## Requirements
- SPT 5.0.x

No other mods are needed. WTT-CommonLib (used by the SPT 4.1 port) and Arys-CustomAssetImporter (used by 1.1.4) are no longer required.

## Install
Extract the zip into the game root. It goes to `SPT_Runtime/user/mods/ChoccyRPG7`.

## What changed from 1.1.4
- The server mod is rewritten in C# against SPT 5's own API. The items are created with SPT's `CustomItemService`. The Prapor assort, the weapon preset, the inventory slots and the Reserve loose loot are written straight into the database. The data stays as JSON in `db/`:
  - `db/CustomItems/*.json`: items keyed by new ID (clone source, parent, handbook, prices, `overrideProperties`, locales, `addtoInventorySlots`, `weaponPresets`).
  - `db/CustomAssortSchemes/*.json`: trader assorts keyed by trader nickname or ID (`items`, `barter_scheme`, `loyal_level_items`).
  - `db/CustomLootspawns/CustomSpawnpoints/*.json`: loose-loot spawnpoints keyed by map ID. They are appended when the map's loot is first loaded.
- The PG-7VL uses the vanilla `spg_explosion` effect, the same one the 1.1.4 release used. The custom `rpg_explosion` particle depended on Arys-CustomAssetImporter and is no longer loaded.
- Reserve loose-loot spawnpoints now set `Root` to the root item's ID.
- The bundles are re-linked to the SPT 5.0 EFT (Unity 6) vanilla bundles; see below.

## Bundle re-link
The original bundles point at pre-1.0 EFT vanilla bundles (shaders, cubemaps, hand animations, weapon audio, muzzle effects). Those have since been rebuilt with new CAB names and pathIDs, which left the materials magenta and the prefab's vanilla references dangling. The build rewrites those references in place:
- Shader: `Reflect-BumpSpecSMap` (`p0/Reflective/Bumped Specular SMap`). The materials' property set is identical to vanilla.
- Reflection cubemap: `patron_cubemap_metall`. This is an approximation.
- Hand animation clips: matched exactly by animator state name against the vanilla FN GL40, RShG-2 and M32.
- Muzzle, smoke, heat-haze and blend-option fields: taken from the vanilla GL40/M32 (BlendOptions from the RShG-2). These were checked against the SPT 5.0 vanilla weapons.
- Handling sounds: matched by clip family (hand grip, mag pouch in/out, switcher, spin), following vanilla conventions. The single-clip events are best matches.
- Hands animator layer: the original controller has an empty `Base Layer` at index 0 and `Hands` at 1, the pre-SPT 5 layout. The SPT 5 client reads the hands state from layer 0 (vanilla controllers all have `Hands` first). Its idle check never found `IDLE`, so a weapon that reloads only through the barrel could not aim down sights. The build swaps the two layers and remaps the layer indexes that depend on them: the state-machine-behaviour ranges and `WeaponPrefab.LayersDefaultStates`.

`bundles/rpg7/` holds Choccy's **unmodified** bundles. The build patches them:
- `tools/bundle-patch/mapping.json`: the old→new reference table for SPT 5.0, one note per entry.
- `apply_rpg7.py`: runs during `dotnet build`, writing to `obj/patched-bundles/`. It needs Python 3 (standard library only) on PATH, or `-p:PythonExe=<path>`. The game install is not needed.
- `translate.py`: carries `mapping.json` to a new game build by asset identity (container path, class and name). This is how the SPT 4.1.6 mapping was moved to SPT 5.0, where every vanilla pathID changed but the CAB names did not. Rerun it if an EFT update rebuilds the vanilla bundles again:
  `python -I tools/bundle-patch/translate.py tools/bundle-patch/mapping.json "<old game>/EscapeFromTarkov_Data/StreamingAssets/Windows" "<new game>/EscapeFromTarkov_Data/StreamingAssets/Windows" tools/bundle-patch/mapping.json`
- `map_rpg7.py`: derived the original mapping from an SPT 4.1.x install. It does not work against SPT 5.0, because the vanilla weapon controllers there no longer have the `LActions` layer it matches hand clips through.

The bundles themselves stay Unity 2019 builds. Unity 6 loads them in the same way Unity 2022 did, but this needs in-game confirmation.

## Config
`config.json` sets `ExplosionMin` and `ExplosionMax`, the PG-7VL's min/max explosion distance.

## Build
SPT 5.0 packages are not on NuGet, so the project builds against the DLLs of a local SPT 5 install, by default `%APPDATA%\SPT 5\SPT_Runtime`. Override this with `-p:SPTPath=<install root>` or `-p:SptRuntimeDir=<path to SPT_Runtime>`.

Run `dotnet build -c Release`. It stages `dist/` and writes `ChoccyRPG7-<version>.zip`. Add `-p:DeployToGame=true` to also copy the mod into `$(SPTPath)`.
