"""Apply mapping.json to Choccy's original RPG-7 bundles so they load in SPT 5.0 EFT (Unity 6).

Runs at build time. Needs only Python 3 (standard library) and the original bundles; it never
reads the game. Bundles that reference none of the old vanilla bundles are copied unchanged.
Edits are in place (same-size CAB names and 12-byte references); unchanged compressed blocks are
kept as they are and every output is read back and checked.

usage: python -I apply_rpg7.py <original bundles dir> <out dir> [mapping.json]
"""
import sys, os, struct, json, shutil, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unityfs, serfile

SRC, OUT = sys.argv[1], sys.argv[2]
MAPFILE = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mapping.json')
J = json.load(open(MAPFILE, encoding='utf-8'))
OLD, NEW = J['oldCabs'], J['newCabs']
M = {(r['from'][0], r['from'][1]): tuple(r['to']) for r in J['refs']}
FALLBACK = {k: tuple(v['to']) for k, v in J.get('fallback', {}).items()}

# never write over the originals
if os.path.realpath(OUT) == os.path.realpath(SRC) or os.path.realpath(SRC).startswith(os.path.realpath(OUT) + os.sep):
    raise SystemExit(f'refusing to write into the source folder: {OUT}')


def hands_layer_first(data, m, changed):
    """Move each AnimatorController's 'Hands' layer to index 0, in place.

    Choccy's controller uses the pre-SPT 5 layout (empty 'Base Layer' at 0, 'Hands' at 1). The SPT 5
    client reads the hands state from layer 0 (FirearmsAnimator.HANDS_LAYER_INDEX; 1 in SPT 4.1), so
    IsIdling() never saw IDLE and the idle state refused to aim (OnlyBarrel reload mode). Swapping the
    two layer entries keeps every byte count; the indexes that name a layer are remapped to match.
    """
    out = []
    ctrls = {}
    for opid, start, size, cid, tree in m['objects']:
        if cid != 91: continue
        obj = bytes(data[start:start + size])
        v, _ = serfile.read_value(tree, obj)
        tos = {e['first']: e['second'] for e in v['m_TOS']}
        layers = [L['data'] for L in v['m_Controller']['m_LayerArray']]
        names = [tos.get(L['m_Binding']) for L in layers]
        if 'Hands' not in names or names.index('Hands') == 0: continue
        h = names.index('Hands')
        # synchronized layers share a state machine; none expected, and they would need their own remap
        assert len({L['m_StateMachineIndex'] for L in layers}) == len(layers), (v['m_Name'], 'synced layers')
        spans = {}
        serfile.walk(tree, obj, on_span=lambda p, s, e: spans.__setitem__(p, (s, e)))
        lp = f"{tree[0]['type']}.m_Controller.m_LayerArray.Array"
        el = [spans[f'{lp}[{k}]'] for k in range(len(layers))]
        assert all(el[k][1] == el[k + 1][0] for k in range(len(el) - 1)) and el[0][0] % 4 == 0
        order = list(range(len(layers))); order[0], order[h] = h, 0
        new = b''.join(obj[el[k][0]:el[k][1]] for k in order)
        assert len(new) == el[-1][1] - el[0][0]
        data[start + el[0][0]:start + el[-1][1]] = new; changed.update(range(start + el[0][0], start + el[-1][1]))
        remap = {0: h, h: 0}
        rp = f"{tree[0]['type']}.m_StateMachineBehaviourVectorDescription.m_StateMachineBehaviourRanges.Array["
        nb = 0
        for p, (s, e) in spans.items():
            if p.startswith(rp) and p.endswith('.first.m_LayerIndex'):
                li = struct.unpack_from('<I', obj, s)[0]
                if li in remap:
                    struct.pack_into('<I', data, start + s, remap[li]); changed.update(range(start + s, start + e)); nb += 1
        ctrls[opid] = (h, len(layers))
        out.append(f"{v['m_Name']}: layers {names} -> {[names[k] for k in order]}, {nb} behaviour ranges remapped")
    if not ctrls: return out
    # WeaponPrefab.LayersDefaultStates holds one default state per layer of its controller
    for opid, start, size, cid, tree in m['objects']:
        if cid != 114 or not any(n['name'] == 'LayersDefaultStates' for n in tree): continue
        obj = bytes(data[start:start + size])
        ref = serfile.field(tree, obj, '_originalAnimatorController')
        if not ref or ref[1] != 0 or ref[2] not in ctrls: continue
        h, n = ctrls[ref[2]]
        spans = {}
        serfile.walk(tree, obj, on_span=lambda p, s, e: spans.__setitem__(p, (s, e)))
        s, e = spans[f"{tree[0]['type']}.LayersDefaultStates.Array"]
        cnt = struct.unpack_from('<i', obj, s)[0]
        assert cnt == n, ('LayersDefaultStates count', cnt, n)
        vals = list(struct.unpack_from(f'<{cnt}i', obj, s + 4))
        vals[0], vals[h] = vals[h], vals[0]
        struct.pack_into(f'<{cnt}i', data, start + s + 4, *vals); changed.update(range(start + s, e + start))
        out.append(f'WeaponPrefab.LayersDefaultStates -> {vals}')
    return out


def patch(fname):
    path = os.path.join(SRC, fname)
    uver, nodes, data = unityfs.unpack(path)
    data = bytearray(data)
    b = bytes(data[:nodes[0][2]])
    m = serfile.parse(b)
    changed = set()
    notes = hands_layer_first(data, m, changed)
    if not any(c.encode() in data for c in OLD):
        if not changed:
            os.makedirs(OUT, exist_ok=True); shutil.copyfile(path, os.path.join(OUT, fname))
            print(f'{fname}: no old vanilla references, copied unchanged'); return
        finish(fname, path, nodes, data, changed, notes); return
    # externals: old slot -> old key ; plan new key per slot
    slot_old = {}
    for k, (p, s, e) in enumerate(m['externals'], 1):
        cab = p.split('/')[1]
        if cab in OLD: slot_old[k] = OLD[cab]
    # decide new key for each PPtr
    edits = []
    for opid, start, size, cid, tree in m['objects']:
        def cb(pth, f, q, o, start=start):
            if f not in slot_old: return
            okey = slot_old[f]
            if (okey, q) in M: nk, nq = M[(okey, q)]
            elif okey in FALLBACK: nk, nq = FALLBACK[okey]
            else: raise SystemExit(f'UNMAPPED {fname} {pth} {okey} {q}')
            edits.append((start + o, f, okey, nk, nq, pth))
        serfile.walk(tree, b[start:start + size], cb)
    # slot assignment: keep each slot's own key if still needed, else give it to a needed key
    need = sorted({e[3] for e in edits})
    slot_new = {}
    for k, ok in slot_old.items():
        if ok in need and ok not in slot_new.values(): slot_new[k] = ok
    for k in slot_old:
        if k not in slot_new:
            rest = [n for n in need if n not in slot_new.values()]
            if rest: slot_new[k] = rest[0]
    assert set(need) <= set(slot_new.values()), (fname, need, slot_new)
    key_slot = {v: k for k, v in slot_new.items()}
    for k, nk in slot_new.items():
        p, s, e = m['externals'][k - 1]
        oc = p.split('/')[1].encode(); nc = NEW[nk].encode(); assert len(oc) == len(nc)
        seg = bytes(data[s:e]); assert seg.count(oc) == 2, seg
        data[s:e] = seg.replace(oc, nc); changed.update(range(s, e))
    # unused old slots (none expected) -> leave
    for off, f, okey, nk, nq, pth in edits:
        struct.pack_into('<iq', data, off, key_slot[nk], nq); changed.update(range(off, off + 12))
    kinds = collections.Counter((okey, nk) for _, _, okey, nk, _, _ in edits)
    notes.insert(0, f'{len(edits)} refs re-pointed {dict(kinds)}; externals {[(k, slot_old[k], "->", v) for k, v in slot_new.items()]}')
    finish(fname, path, nodes, data, changed, notes)


def finish(fname, path, nodes, data, changed, notes):
    # sanity re-parse
    m2 = serfile.parse(bytes(data[:nodes[0][2]]))
    for opid, start, size, cid, tree in m2['objects']:
        assert serfile.walk(tree, bytes(data[start:start + size])) == size
    repack(path, os.path.join(OUT, fname), bytes(data), changed)
    for n in notes: print(f'{fname}: {n}')


def repack(src, dst, data, changed):
    b = open(src, 'rb').read(); i = 0
    sig, i = unityfs.cstr(b, i); ver = struct.unpack('>I', b[i:i + 4])[0]; i += 4
    uv, i = unityfs.cstr(b, i); ur, i = unityfs.cstr(b, i)
    size, csz, usz, flags = struct.unpack('>qIII', b[i:i + 20]); i += 20
    if ver >= 7: i = (i + 15) & ~15
    if flags & 0x80: info = b[len(b) - csz:]
    else: info = b[i:i + csz]; i += csz
    info = unityfs.decomp(info, usz, flags)
    if flags & 0x200: i = (i + 15) & ~15
    j = 16; nb = struct.unpack('>i', info[j:j + 4])[0]; j += 4
    blocks = [struct.unpack('>IIH', info[j + 10 * k:j + 10 * k + 10]) for k in range(nb)]
    nodes_raw = info[j + 10 * nb:]
    out_blocks, payload = [], bytearray()
    uoff = 0; coff = i
    lo, hi = (min(changed), max(changed)) if changed else (1, 0)
    for u, c, f in blocks:
        hit = any(uoff <= x < uoff + u for x in range(max(lo, uoff), min(hi, uoff + u - 1) + 1) if x in changed)
        if hit:
            out_blocks.append((u, u, f & ~0x3F)); payload += data[uoff:uoff + u]
        else:
            out_blocks.append((u, c, f)); payload += b[coff:coff + c]
        uoff += u; coff += c
    new_info = info[:16] + struct.pack('>i', nb) + b''.join(struct.pack('>IIH', *x) for x in out_blocks) + nodes_raw
    nflags = (flags & ~0x3F & ~0x80 & ~0x200) | 0x40
    head = bytearray(sig.encode() + b'\0' + struct.pack('>I', ver) + uv.encode() + b'\0' + ur.encode() + b'\0')
    hdr_len = len(head) + 20
    if ver >= 7: hdr_len = (hdr_len + 15) & ~15
    total = hdr_len + len(new_info) + len(payload)
    head += struct.pack('>qIII', total, len(new_info), len(new_info), nflags)
    head += b'\0' * (hdr_len - len(head))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'wb').write(bytes(head) + new_info + payload)
    # verify round-trip
    _, n2, d2 = unityfs.unpack(dst); assert d2 == data, 'round-trip mismatch'
    print(f'  wrote {os.path.basename(dst)}: {os.path.getsize(src)} -> {total} bytes, {sum(1 for x in out_blocks if (x[2] & 0x3F) == 0 and x[0] == x[1])}/{nb} blocks stored raw')


for fname in sorted(f for f in os.listdir(SRC) if f.endswith('.bundle')):
    patch(fname)
