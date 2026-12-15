"""Minimal read-only UnityFS bundle unpacker (LZ4/LZ4HC/LZMA/none). Writes the raw
decompressed data stream so it can be grepped. No third-party deps."""
import struct, lzma, sys
from pathlib import Path


def lz4_block(src: bytes, usize: int) -> bytes:
    dst = bytearray()
    i = 0
    n = len(src)
    while i < n:
        tok = src[i]; i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1; lit += b
                if b != 255: break
        dst += src[i:i + lit]; i += lit
        if i >= n: break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255: break
        ml += 4
        start = len(dst) - off
        for k in range(ml):
            dst.append(dst[start + k])
    return bytes(dst[:usize])


def lzma_unity(src: bytes, usize: int) -> bytes:
    props = src[0]; dict_size = struct.unpack("<I", src[1:5])[0]
    lc = props % 9; props //= 9; lp = props % 5; pb = props // 5
    d = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[{"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": lc, "lp": lp, "pb": pb}])
    return d.decompress(src[5:], usize)


def decomp(data, usize, flags):
    c = flags & 0x3F
    if c == 0: return data
    if c == 1: return lzma_unity(data, usize)
    if c in (2, 3): return lz4_block(data, usize)
    raise ValueError(f"compression {c}")


def cstr(b, i):
    j = b.index(b"\0", i); return b[i:j].decode(), j + 1


def unpack(path):
    b = Path(path).read_bytes()
    i = 0
    sig, i = cstr(b, i)
    ver = struct.unpack(">I", b[i:i + 4])[0]; i += 4
    uver, i = cstr(b, i); urev, i = cstr(b, i)
    size, csz, usz, flags = struct.unpack(">qIII", b[i:i + 20]); i += 20
    if ver >= 7: i = (i + 15) & ~15
    if flags & 0x80:
        info = b[len(b) - csz:]
    else:
        info = b[i:i + csz]; i += csz
    info = decomp(info, usz, flags)
    if flags & 0x200: i = (i + 15) & ~15
    j = 16
    nblocks = struct.unpack(">i", info[j:j + 4])[0]; j += 4
    blocks = []
    for _ in range(nblocks):
        u, c, f = struct.unpack(">IIH", info[j:j + 10]); j += 10; blocks.append((u, c, f))
    nnodes = struct.unpack(">i", info[j:j + 4])[0]; j += 4
    nodes = []
    for _ in range(nnodes):
        off, sz, fl = struct.unpack(">qqI", info[j:j + 20]); j += 20
        name, j = cstr(info, j); nodes.append((name, off, sz))
    out = bytearray()
    for u, c, f in blocks:
        out += decomp(b[i:i + c], u, f); i += c
    return uver, nodes, bytes(out)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        uver, nodes, data = unpack(p)
        print(f"== {Path(p).name} unity={uver} nodes={[(n, s) for n, o, s in nodes]}")
        Path(p + ".raw").write_bytes(data) if False else None
        outdir = Path(sys.argv[0]).parent / "raw"; outdir.mkdir(exist_ok=True)
        (outdir / (Path(p).name + ".raw")).write_bytes(data)


def read_head(path, need=None):
    """Decompress only the first blocks of node 0 until `need` bytes (or the serialized
    header+metadata) are available. Returns (nodes, bytes)."""
    import struct as st
    f = open(path, 'rb'); b = f.read(1 << 20)
    i = 0
    sig, i = cstr(b, i); ver = st.unpack('>I', b[i:i+4])[0]; i += 4
    _, i = cstr(b, i); _, i = cstr(b, i)
    size, csz, usz, flags = st.unpack('>qIII', b[i:i+20]); i += 20
    if ver >= 7: i = (i + 15) & ~15
    if flags & 0x80:
        f.seek(-csz, 2); info = f.read()
    else:
        info = b[i:i+csz]; i += csz
    info = decomp(info, usz, flags)
    if flags & 0x200: i = (i + 15) & ~15
    j = 16; nb = st.unpack('>i', info[j:j+4])[0]; j += 4
    blocks = []
    for _ in range(nb):
        blocks.append(st.unpack('>IIH', info[j:j+10])); j += 10
    nn = st.unpack('>i', info[j:j+4])[0]; j += 4
    nodes = []
    for _ in range(nn):
        off, sz, fl = st.unpack('>qqI', info[j:j+20]); j += 20
        n, j = cstr(info, j); nodes.append((n, off, sz))
    out = bytearray(); f.seek(i)
    for u, c, fl in blocks:
        out += decomp(f.read(c), u, fl)
        if len(out) >= 64:
            hb = bytes(out)
            msize = st.unpack('>I', hb[0:4])[0]; v = st.unpack('>I', hb[8:12])[0]
            if v >= 22: msize = st.unpack('>I', hb[20:24])[0]; hdr = 48
            else: hdr = 20
            if len(out) >= (need or hdr + msize + 64): break
    return nodes, bytes(out)
