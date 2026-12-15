import sys, collections; sys.path.insert(0, __import__('os').path.dirname(__file__))
import refs, serfile
def D(x): return x['data'] if isinstance(x, dict) and set(x) == {'data'} else x
def clip_states(b, m):
    """-> (clips list of (fid,pid,offset)), {clip_index: set(state-key)}"""
    for opid,start,size,cid,tree in m['objects']:
        if cid != 91: continue
        v,_ = serfile.read_value(tree, b[start:start+size])
        tos = {p['first'] if isinstance(p,dict) else p[0]: (p['second'] if isinstance(p,dict) else p[1]) for p in v['m_TOS']}
        clips = [(c[1], c[2], start + c[3]) for c in v['m_AnimationClips']]
        uses = collections.defaultdict(set)
        for smi, sm in enumerate(v['m_Controller']['m_StateMachineArray']):
            sm = D(sm)
            for st in sm['m_StateConstantArray']:
                st = D(st)
                name = tos.get(st['m_FullPathID'], f"#{st['m_FullPathID']}")
                for bti, bt in enumerate(st['m_BlendTreeConstantArray']):
                    bt = D(bt)
                    for ni, nd in enumerate(bt['m_NodeArray']):
                        nd = D(nd)
                        if nd['m_ClipID'] != 0xFFFFFFFF and nd['m_ClipID'] < len(clips):
                            uses[nd['m_ClipID']].add((name, bti, ni))
        return clips, uses, tos
