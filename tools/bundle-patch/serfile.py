"""Minimal Unity SerializedFile metadata parser (versions 17-23): object table + externals."""
import struct
_C = "AABB AnimationClip AnimationCurve AnimationState Array Base BitField bitset bool char ColorRGBA Component data deque double dynamic_array FastPropertyName first float Font GameObject Generic_Mono GradientNEW GUID GUIStyle int list long_long map Matrix4x4f MdFour MonoBehaviour MonoScript m_ByteSize m_Curve m_EditorClassIdentifier m_EditorHideFlags m_Enabled m_ExtensionPtr m_GameObject m_Index m_IsArray m_IsStatic m_MetaFlag m_Name m_ObjectHideFlags m_PrefabInternal m_PrefabParentObject m_Script m_StaticEditorFlags m_Type m_Version Object pair PPtr<Component> PPtr<GameObject> PPtr<Material> PPtr<MonoBehaviour> PPtr<MonoScript> PPtr<Object> PPtr<Prefab> PPtr<Sprite> PPtr<TextAsset> PPtr<Texture> PPtr<Texture2D> PPtr<Transform> Prefab Quaternionf Rectf RectInt RectOffset second set short size SInt16 SInt32 SInt64 SInt8 staticvector string TextAsset TextMesh Texture Texture2D Transform TypelessData UInt16 UInt32 UInt64 UInt8 unsigned_int unsigned_long_long unsigned_short vector Vector2f Vector3f Vector4f m_ScriptingClassIdentifier Gradient Type* int2_storage int3_storage BoundsInt m_CorrespondingSourceObject m_PrefabInstance m_PrefabAsset FileSize Hash128".split()
COMMON = {}
_o = 0
for _w in _C:
    _w = _w.replace("_", " ") if _w in ("Generic_Mono", "long_long", "unsigned_int", "unsigned_long_long", "unsigned_short") else _w
    COMMON[_o] = _w; _o += len(_w) + 1


class R:
    def __init__(self, b, i=0, le=True):
        self.b, self.i, self.e = b, i, "<" if le else ">"

    def u(self, fmt):
        f = self.e + fmt
        v = struct.unpack_from(f, self.b, self.i); self.i += struct.calcsize(f)
        return v[0] if len(v) == 1 else v

    def cstr(self):
        j = self.b.index(b"\0", self.i); s = self.b[self.i:j].decode("utf-8", "replace"); self.i = j + 1; return s

    def align(self, n=4):
        self.i = (self.i + n - 1) & ~(n - 1)


def parse(b):
    """b = bytes of the serialized file (at least header+metadata)."""
    h = R(b, 0, le=False)
    msize, fsize, ver, doff = h.u("IIII")
    endian = b[16]; h.i = 20
    if ver >= 22:
        msize = h.u("I"); fsize = h.u("q"); doff = h.u("q"); h.u("q")
    r = R(b, h.i, le=(endian == 0))
    uver = r.cstr(); platform = r.u("i"); tt = r.u("?")
    types = []
    ntypes = r.u("i")

    def read_type(is_ref):
        cid = r.u("i"); stripped = r.u("?"); sidx = r.u("h")
        blob_end = None
        if ver >= 23:
            # Unity 6: hashes, then [u32 blobSize]['mhtt'][u32 version] before the tree
            m = r.b.find(b'mhtt', r.i, r.i + 64)
            if tt:
                assert m >= 0, 'v23 type tree magic not found'
                blob_end = m + struct.unpack_from('<I', r.b, m - 4)[0]
                r.i = m + 8
            else:
                r.i += 32 if (sidx >= 0 or cid == 114) else 32
        else:
            if (is_ref and True) or sidx >= 0 or cid == 114:
                r.i += 16
            r.i += 16
        tree = None
        if tt:
            nn = r.u("i"); sb = r.u("i")
            nsz = 32 if ver >= 19 else 24
            raw = r.b[r.i:r.i + nn * nsz]; r.i += nn * nsz
            strs = r.b[r.i:r.i + sb]; r.i += sb
            tree = []
            for k in range(nn):
                v, lvl, fl, to, no, bs, idx, mf = struct.unpack_from('<HBBIIiii', raw, k * nsz)
                def gs(o):
                    if o & 0x80000000: return COMMON.get(o & 0x7FFFFFFF, f'#c{o & 0x7FFFFFFF}')
                    return strs[o:strs.index(b'\0', o)].decode()
                tree.append(dict(level=lvl, array=bool(fl & 1), type=gs(to), name=gs(no), size=bs, meta=mf))
            if blob_end is not None:
                assert r.i == blob_end, ('v23 blob size mismatch', r.i, blob_end)
            if ver >= 21:
                if is_ref:
                    r.cstr(); r.cstr(); r.cstr()
                else:
                    n = r.u("i"); r.i += 4 * n
        return (cid, tree)

    for _ in range(ntypes):
        types.append(read_type(False))
    nobj = r.u("i")
    objs = []
    for _ in range(nobj):
        r.align(4)
        pid = r.u("q")
        start = r.u("q") if ver >= 22 else r.u("I")
        size = r.u("I"); tidx = r.u("i")
        objs.append((pid, start + doff, size, types[tidx][0] if tidx < len(types) else -1, types[tidx][1] if tidx < len(types) else None))
    nscript = r.u("i")
    for _ in range(nscript):
        r.u("i"); r.align(4); r.u("q")
    ext_off = []
    next_ = r.u("i")
    exts = []
    for _ in range(next_):
        start = r.i
        r.cstr(); r.i += 16; r.u("i"); path = r.cstr()
        exts.append((path, start, r.i))
    return dict(types=types, version=ver, unity=uver, typetree=tt, objects=objs, externals=exts, data_offset=doff, metadata_size=msize)


def walk(tree, data, on_pptr=None, on_span=None):
    """Walk an object's bytes with its type tree. Calls on_pptr(path, fid, pid, offset), and
    on_span(path, start, end) for every node read (not for elements of plain-value arrays).
    Returns bytes consumed."""
    kids = [[] for _ in tree]
    stack = []
    for i, n in enumerate(tree):
        while stack and tree[stack[-1]]['level'] >= n['level']:
            stack.pop()
        if stack: kids[stack[-1]].append(i)
        stack.append(i)
    pos = [0]

    def align():
        pos[0] = (pos[0] + 3) & ~3

    def rd(i, path):
        n = tree[i]; ch = kids[i]; start = pos[0]
        if n['array']:
            cnt = struct.unpack_from('<i', data, pos[0])[0]; pos[0] += 4
            el = ch[1]; e = tree[el]
            if not kids[el] and e['size'] > 0:
                pos[0] += cnt * e['size']
            else:
                for k in range(cnt): rd(el, f"{path}[{k}]")
        elif not ch:
            pos[0] += n['size']
        elif len(ch) == 2 and n['size'] == 12 and tree[ch[0]]['size'] == 4 and tree[ch[1]]['size'] == 8 and not kids[ch[0]] and not kids[ch[1]]:
            fid, pid = struct.unpack_from('<iq', data, pos[0])
            if on_pptr: on_pptr(path, fid, pid, pos[0])
            pos[0] += 12
        else:
            for c in ch: rd(c, f"{path}.{tree[c]['name']}")
        if n['meta'] & 0x4000: align()
        if on_span: on_span(path, start, pos[0])

    rd(0, tree[0]['type'])
    return pos[0]


def read_value(tree, data):
    """Full type-tree decode into python values. PPtrs -> ('PPtr', fid, pid, offset)."""
    kids = [[] for _ in tree]; stack = []
    for i, n in enumerate(tree):
        while stack and tree[stack[-1]]['level'] >= n['level']: stack.pop()
        if stack: kids[stack[-1]].append(i)
        stack.append(i)
    pos = [0]
    PRIM = {'bool': '?', 'char': 'c', 'SInt8': 'b', 'UInt8': 'B', 'SInt16': 'h', 'short': 'h', 'UInt16': 'H', 'unsigned short': 'H',
            'int': 'i', 'SInt32': 'i', 'UInt32': 'I', 'unsigned int': 'I', 'Type*': 'I', 'float': 'f', 'double': 'd',
            'SInt64': 'q', 'long long': 'q', 'UInt64': 'Q', 'unsigned long long': 'Q', 'FileSize': 'Q'}

    def rd(i):
        n = tree[i]; ch = kids[i]
        if n['array']:
            cnt = struct.unpack_from('<i', data, pos[0])[0]; pos[0] += 4
            el = ch[1]; e = tree[el]
            if not kids[el] and e['size'] > 0:
                raw = data[pos[0]:pos[0] + cnt * e['size']]; pos[0] += cnt * e['size']
                f = PRIM.get(e['type'])
                v = raw if (f in ('c', 'B') or f is None) else list(struct.unpack('<%d%s' % (cnt, f), raw))
            else:
                v = [rd(el) for _ in range(cnt)]
        elif not ch:
            f = PRIM.get(n['type'])
            v = struct.unpack_from('<' + f, data, pos[0])[0] if f and struct.calcsize(f) == n['size'] else data[pos[0]:pos[0] + n['size']]
            pos[0] += n['size']
        elif len(ch) == 2 and n['size'] == 12 and tree[ch[0]]['size'] == 4 and tree[ch[1]]['size'] == 8 and not kids[ch[0]] and not kids[ch[1]]:
            fid, pid = struct.unpack_from('<iq', data, pos[0]); v = ('PPtr', fid, pid, pos[0]); pos[0] += 12
        elif n['type'] == 'string' and len(ch) == 1:
            a = rd(ch[0]); v = a.decode('utf-8', 'replace') if isinstance(a, (bytes, bytearray)) else a
        else:
            v = {}
            for c in ch:
                v[tree[c]['name']] = rd(c)
            if len(ch) == 1 and tree[ch[0]]['array']:
                v = v[tree[ch[0]]['name']]
        if n['meta'] & 0x4000: pos[0] = (pos[0] + 3) & ~3
        return v

    v = rd(0)
    return v, pos[0]


def field(tree, data, want='m_Name'):
    """Read one top-level field (default m_Name) without decoding the rest."""
    kids = [[] for _ in tree]; stack = []
    for i, n in enumerate(tree):
        while stack and tree[stack[-1]]['level'] >= n['level']: stack.pop()
        if stack: kids[stack[-1]].append(i)
        stack.append(i)
    sub = lambda i: [tree[i]] + [x for c in kids[i] for x in sub(c)] if False else None
    def subtree(i):
        out = []; base = tree[i]['level']
        for j in range(i, len(tree)):
            if j > i and tree[j]['level'] <= base: break
            out.append(dict(tree[j], level=tree[j]['level'] - base))
        return out
    pos = 0
    for c in kids[0]:
        st = subtree(c)
        if tree[c]['name'] == want:
            v, _ = read_value(st, data[pos:]); return v
        pos += walk(st, data[pos:])
    return None
