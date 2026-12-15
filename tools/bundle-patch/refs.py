import sys, struct, collections; sys.path.insert(0, __import__('os').path.dirname(__file__))
import serfile, unityfs
NEWCAB = {
 'muzzlejets':'CAB-94ccb8b72c3ea23ac9c12072d12e3f0d', 'hands':'CAB-b2f2d5fadcc105de0af445e424050483',
 'generic':'CAB-af69726c2431326dc3ec1c765872ba92', 'heathaze':'CAB-bbdf1229f51d0e71a6f7e94f4824893e',
 'blend':'CAB-ee0c3dea0ba3f30ee3c92f1d20fc561e', 'muzzleflash':'CAB-5199705506ff9493d3527ced9ad022ec',
 'smoke':'CAB-8abb9e90ecd3e3f8d513b41b1916b6ca', 'shaders':'CAB-56d919bd5479d38f741da52a6beef92f', 'cubemaps':'CAB-4d8a4131cf377709ee7c7e960f65d349'}
OLDCAB = {'CAB-6915bb931b57db7d71cb908b17dcadbc':'muzzlejets','CAB-89a69208323208784e16aede69cc0400':'hands',
 'CAB-639ece6b5db3cdc5db9b1d3bfd8e2978':'generic','CAB-969253d045439edb5ba45d07d82aae5e':'heathaze',
 'CAB-d75d69e2cde18dfff2e9f77a77a04790':'blend','CAB-f0363bec6a0480206375208c760c4cf3':'muzzleflash',
 'CAB-f2b9ad80da58818cc4b7b2c7c0912fa8':'smoke','CAB-1dc8d26be8722a766953ce9d8a444e8c':'shaders','CAB-bbf13a8cb4c78fcb606eec94701adda6':'cubemaps'}
def load(path=None, raw=None):
    if raw: b=open(raw[0],'rb').read()[:raw[1]]
    else:
        u,nodes,data=unityfs.unpack(path); b=data[:nodes[0][2]]
    return b, serfile.parse(b)
def collect(b, m, cabmap):
    """-> list of (objpid, cid, path, bundlekey, pid, abs_offset) for refs into known bundles"""
    ext={}
    for k,(p,_,_) in enumerate(m['externals'],1):
        cab=p.split('/')[1] if p.startswith('archive:') else p
        if cab in cabmap: ext[k]=cabmap[cab]
    out=[]
    for opid,start,size,cid,tree in m['objects']:
        if cid==142: continue
        def cb(p,f,q,o,opid=opid,cid=cid,start=start):
            if f in ext: out.append((opid,cid,p,ext[f],q,start+o))
        serfile.walk(tree,b[start:start+size],cb)
    return out
