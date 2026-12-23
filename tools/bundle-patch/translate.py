"""Translate mapping.json targets from one game build to another by asset identity
(container path, class ID and m_Name). Used to carry the SPT 4.1.6 mapping to SPT 5.0, where
every vanilla pathID changed but the CAB names and assets did not.
usage: python -I translate.py mapping.json <old game StreamingAssets/Windows> <new ...Windows> out.json"""
import sys, os, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serfile, unityfs
MAP, G_OLD, G_NEW, OUTF = sys.argv[1:5]
DEPS = {'shaders': 'shaders', 'cubemaps': 'cubemaps', 'blend': 'assets/content/audio/blendoptions/assets.bundle',
        'generic': 'assets/content/audio/weapons/generic', 'hands': 'assets/content/weapons/additional_hands/client_assets.bundle',
        'muzzlejets': 'assets/content/weapons/wip/kibas tuning prefabs/muzzlejets_templates/default_assets.bundle',
        'heathaze': 'assets/systems/effects/heathaze/defaultheathaze.bundle',
        'muzzleflash': 'assets/systems/effects/muzzleflash/muzzleflash.bundle', 'smoke': 'assets/systems/effects/smoke.bundle'}
BIG = {'shaders'}  # container-only, avoid full decompress

def ident(game, key, want=None):
    """-> {pid: identity}, {identity: [pids]}"""
    path = os.path.join(game, DEPS[key])
    nodes, head = unityfs.read_head(path)
    m = serfile.parse(head)
    ab = [o for o in m['objects'] if o[3] == 142][0]
    nodes, head = unityfs.read_head(path, need=ab[1] + ab[2])
    v, _ = serfile.read_value(ab[4], head[ab[1]:ab[1] + ab[2]])
    cont = {e['second']['asset'][2]: e['first'].lower() for e in v['m_Container']}
    ids = {}
    if key in BIG:
        for o in m['objects']:
            if o[0] in cont: ids[o[0]] = ('c', cont[o[0]])
    else:
        u, nodes, data = unityfs.unpack(path); b = data[:nodes[0][2]]; m = serfile.parse(b)
        for pid, start, size, cid, tree in m['objects']:
            if cid == 142 or (want is not None and pid not in want): continue
            try: nm = serfile.field(tree, b[start:start + size])
            except Exception: nm = None
            ids[pid] = (cont.get(pid), cid, nm)
    rev = collections.defaultdict(list)
    for p, i in ids.items(): rev[i].append(p)
    return ids, rev

J = json.load(open(MAP, encoding='utf-8'))
want = collections.defaultdict(set)
for r in J['refs']: want[r['to'][0]].add(r['to'][1])
for v in J['fallback'].values(): want[v['to'][0]].add(v['to'][1])
trans, problems = {}, []
for key in sorted(want):
    io, ro = ident(G_OLD, key, want[key])
    inew, rnew = ident(G_NEW, key)
    for p in sorted(want[key]):
        i = io.get(p)
        cands = rnew.get(i, []) if i else []
        if i is None: problems.append((key, p, 'no identity in old build'))
        elif len(cands) != 1: problems.append((key, p, i, f'{len(cands)} matches in new build'))
        else: trans[(key, p)] = cands[0]
    print(f'{key}: {sum(1 for (k, _) in trans if k == key)}/{len(want[key])} translated')
for x in problems: print('PROBLEM', x)
if problems: raise SystemExit(1)
for r in J['refs']: r['to'] = [r['to'][0], trans[tuple(r['to'])]]
for v in J['fallback'].values(): v['to'] = [v['to'][0], trans[tuple(v['to'])]]
json.dump(J, open(OUTF, 'w', encoding='utf-8'), indent=1)
print('wrote', OUTF)
