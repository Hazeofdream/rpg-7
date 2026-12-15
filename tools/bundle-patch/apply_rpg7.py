"""Apply mapping.json to Choccy's original RPG-7 bundles so they load in current EFT (Unity 2022).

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


def patch(fname):
    path = os.path.join(SRC, fname)
    uver, nodes, data = unityfs.unpack(path)
    if not any(c.encode() in data for c in OLD):
        os.makedirs(OUT, exist_ok=True); shutil.copyfile(path, os.path.join(OUT, fname))
        print(f'{fname}: no old vanilla references, copied unchanged'); return
    data = bytearray(data)
    b = bytes(data[:nodes[0][2]])
    m = serfile.parse(b)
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
    changed = set()
    for k, nk in slot_new.items():
        p, s, e = m['externals'][k - 1]
        oc = p.split('/')[1].encode(); nc = NEW[nk].encode(); assert len(oc) == len(nc)
        seg = bytes(data[s:e]); assert seg.count(oc) == 2, seg
        data[s:e] = seg.replace(oc, nc); changed.update(range(s, e))
    # unused old slots (none expected) -> leave
    for off, f, okey, nk, nq, pth in edits:
        struct.pack_into('<iq', data, off, key_slot[nk], nq); changed.update(range(off, off + 12))
    # sanity re-parse
    m2 = serfile.parse(bytes(data[:nodes[0][2]]))
    for opid, start, size, cid, tree in m2['objects']:
        assert serfile.walk(tree, bytes(data[start:start + size])) == size
    repack(path, os.path.join(OUT, fname), bytes(data), changed)
    kinds = collections.Counter((okey, nk) for _, _, okey, nk, _, _ in edits)
    print(f'{fname}: {len(edits)} refs re-pointed {dict(kinds)}; externals {[(k, slot_old[k], "->", v) for k, v in slot_new.items()]}')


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
