import sys; sys.path.insert(0, __import__('os').path.dirname(__file__))
import serfile
def events(b, m):
    out = []
    for opid,start,size,cid,tree in m['objects']:
        if cid != 114 or 'AdditionalSounds' not in [n['name'] for n in tree]: continue
        v,_ = serfile.read_value(tree, b[start:start+size])
        for k, e in enumerate(v['AdditionalSounds']):
            out.append((k, e['EventName'], [(c[1], c[2], start + c[3]) for c in e['SoundClips']]))
    return out
