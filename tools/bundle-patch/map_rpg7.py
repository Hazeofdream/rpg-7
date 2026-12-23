"""Work out how Choccy's RPG-7 bundles (built against pre-1.0 EFT, Unity 2019) map onto the
EFT (Unity 2022, SPT 4.1.x) vanilla bundles, and write that table to mapping.json.

Needs the game install. The build itself only runs apply_rpg7.py with the saved mapping.json.

This only works against an SPT 4.1.x install: it matches the hand clips through the LActions
layer of the vanilla weapon controllers, which SPT 5.0 (Unity 6) no longer has. After an EFT
update that rebuilds the vanilla bundles, carry the existing mapping over by asset identity
instead:  python -I translate.py mapping.json <old Windows dir> <new Windows dir> mapping.json

usage: python -I map_rpg7.py <original bundles/rpg7 dir> <game StreamingAssets/Windows dir> [mapping.json]
"""
import sys, os, struct, json, pickle, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unityfs, serfile, refs, animmap, sndmap

SRC, GAME = sys.argv[1], sys.argv[2]
OUTFILE = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mapping.json')
HERE = os.path.dirname(os.path.abspath(__file__))
NEW = refs.NEWCAB
OLD = refs.OLDCAB  # old cab -> bundle key

# ---------------------------------------------------------------- mappings (old key, old pid) -> (new key, new pid)
M = {}
NOTE = {}
# materials: everything used EFT p0/Reflective/Bumped Specular SMap
M[('shaders', -9098473984068178372)] = ('shaders', 6014991791773097075)        # Reflect-BumpSpecSMap.shader
NOTE[('shaders', -9098473984068178372)] = 'shader: Reflect-BumpSpecSMap (p0/Reflective/Bumped Specular SMap)'
CUBE_DEFAULT = ('cubemaps', -2064706391146893937)                               # patron_cubemap_metall.tga
# weapon prefab effect fields (values shared by vanilla GL40 / M32; BlendOptions from RShG-2)
M[('muzzlejets', 4383422729675917497)] = ('muzzleflash', -5450438927989747346)   # JetMaterial
NOTE[('muzzlejets', 4383422729675917497)] = 'JetMaterial (vanilla GL40/M32)'
M[('muzzlejets', 4042767517912546915)] = ('muzzlejets', -7989371759827381274)    # DefaultMuzzlePrefab
NOTE[('muzzlejets', 4042767517912546915)] = 'DefaultMuzzlePrefab (vanilla GL40/M32)'
M[('smoke', 3935318349270080119)] = ('muzzleflash', 4971412153353230903)         # DefaultSmokeport
NOTE[('smoke', 3935318349270080119)] = 'DefaultSmokeport (vanilla GL40/M32)'
M[('heathaze', -1722859121789748773)] = ('heathaze', 2436689972398973056)        # DefaultHeatHazeEffect
NOTE[('heathaze', -1722859121789748773)] = 'DefaultHeatHazeEffect (vanilla GL40/M32)'
M[('muzzleflash', 6928885975919246943)] = ('smoke', -4235262267500873364)        # MonoBehaviour.Material
NOTE[('muzzleflash', 6928885975919246943)] = 'MonoBehaviour.Material (vanilla GL40/M32)'
M[('blend', -4167938611998373072)] = ('blend', 1118075097583843371)              # BlendOptions
NOTE[('blend', -4167938611998373072)] = 'BlendOptions (vanilla RShG-2)'

# hand clips: matched by animator state name against vanilla GL40 / RShG-2 / M32
W = GAME + '/assets/content/weapons/'
rb, rm = refs.load(os.path.join(SRC, 'weapon_rpg7_container.bundle'))
rc, ru, _ = animmap.clip_states(rb, rm)
rhands = {k for k, (p, _, _) in enumerate(rm['externals'], 1) if OLD.get(p.split('/')[1]) == 'hands'}
cand = collections.defaultdict(set)
states = collections.defaultdict(set)
for name in ['fn40gl/weapon_fn_40gl_s_container.bundle', 'rpg26/weapon_bazalt_rshg2_725_container.bundle',
             'm32a1/weapon_milkor_m32a1_msgl_40x46_container.bundle']:
    vb, vm = refs.load(W + name); vc, vu, _ = animmap.clip_states(vb, vm)
    vh = {k for k, (p, _, _) in enumerate(vm['externals'], 1) if p.split('/')[1] == NEW['hands']}
    by = {k: ci for ci, ks in vu.items() for k in ks}
    for i, (f, p, o) in enumerate(rc):
        if f in rhands:
            for k in ru.get(i, ()):
                if k in by and vc[by[k]][0] in vh:
                    cand[p].add(vc[by[k]][1]); states[p].add(k[0])
for old in {p for f, p, o in rc if f in rhands}:
    assert len(cand[old]) == 1, (old, cand[old])
    M[('hands', old)] = ('hands', cand[old].pop())
    NOTE[('hands', old)] = 'hand clip for state ' + ', '.join(sorted(states[old]))

# generic sounds: by family (vanilla conventions); order inside a family is irrelevant (random pick)
names = pickle.load(open(HERE + '/generic_names.pkl', 'rb'))
byname = {v: k for k, v in names.items()}
FAM = {
    'SndWeapIn': ['weap_in'], 'SndWeapOut': ['weap_out'], 'SndHolster': ['weap_out'],
    'SndHandOffOLD': ['weap_handoff'], 'SndArm': ['weap_bolt_handle_out'],
    'SndHammerFire': ['weap_trigger_hammer'], 'SndTriggerFire': ['weap_trigger_empty'],
    'SndHandIn': [f'hand_grip{i}' for i in range(1, 8)],
    'SndMagShow': [f'generic_mag_pouch_out{i}' for i in range(1, 8)],
    'SndMagHide': [f'generic_mag_pouch_in{i}' for i in range(1, 8)],
    'SndSwitch': [f'weapon_light_switcher{i}' for i in range(1, 4)],
    'SndRustle': [f'weapon_generic_rifle_spin{i}' for i in range(1, 11)],
}
SUBSET_OF = {'SndHandOff': 'SndHandIn', 'SndRubMetal': 'SndHandIn', 'SndRustle2': 'SndRustle'}
rgen = {k for k, (p, _, _) in enumerate(rm['externals'], 1) if OLD.get(p.split('/')[1]) == 'generic'}
ev = {n: [p for f, p, o in c if f in rgen] for k, n, c in sndmap.events(rb, rm)}
gmap = {}
for evn in list(FAM) + list(SUBSET_OF):
    fam_ev = SUBSET_OF.get(evn, evn)
    pool = FAM[fam_ev]
    used = {gmap[p] for p in ev.get(fam_ev, []) if p in gmap}
    for p in ev.get(evn, []):
        if p in gmap: continue
        free = [n for n in pool if n not in used] or pool
        gmap[p] = free[0]; used.add(free[0])
for p, n in gmap.items():
    M[('generic', p)] = ('generic', byname[n])
    NOTE[('generic', p)] = 'sound ' + n + '.wav (' + ', '.join(e for e, ps in ev.items() if p in ps) + ')'

# ---------------------------------------------------------------- validate targets exist in the game bundles
DEPS = {'shaders': 'shaders', 'cubemaps': 'cubemaps', 'blend': 'assets/content/audio/blendoptions/assets.bundle',
        'generic': 'assets/content/audio/weapons/generic', 'hands': 'assets/content/weapons/additional_hands/client_assets.bundle',
        'muzzlejets': 'assets/content/weapons/wip/kibas tuning prefabs/muzzlejets_templates/default_assets.bundle',
        'heathaze': 'assets/systems/effects/heathaze/defaultheathaze.bundle',
        'muzzleflash': 'assets/systems/effects/muzzleflash/muzzleflash.bundle', 'smoke': 'assets/systems/effects/smoke.bundle'}
T = {k: (v[0], {int(p): t for p, t in v[1].items()}) for k, v in json.load(open(HERE + '/targets.json')).items()}
TT = {key: T[path][1] for key, path in DEPS.items()}
for (ok, op), (nk, np_) in list(M.items()) + [(('cubemaps', 0), CUBE_DEFAULT)]:
    assert np_ in TT[nk], f'target missing: {nk} {np_}'
print(f'{len(M)} mappings, all targets present in current game bundles')



out = {
    "_readme": "Old (pre-1.0 EFT) -> current EFT references for Choccy's RPG-7 bundles. Generated by map_rpg7.py; applied at build time by apply_rpg7.py.",
    "oldCabs": OLD,
    "newCabs": NEW,
    "fallback": {"cubemaps": {"to": list(CUBE_DEFAULT), "note": "reflection cubemap: patron_cubemap_metall (approximation)"}},
    "refs": [{"from": [ok, op], "to": [nk, np_], "note": NOTE.get((ok, op), "")} for (ok, op), (nk, np_) in sorted(M.items())],
}
json.dump(out, open(OUTFILE, "w", encoding="utf-8"), indent=1)
print("wrote", OUTFILE)
