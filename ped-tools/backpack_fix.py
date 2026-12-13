"""Midnight backpack-specific skin correction in the original mesh pose.
Source GLB inspected: backpack extends rearward behind torso. No UV/mesh rewrite.
"""
import numpy as np

def correct_backpack(V, idx, val, tpl):
    lo, hi = V.min(0), V.max(0)
    H = float(hi[2]-lo[2])
    if not 1.0 < H < 2.5:
        raise RuntimeError("Unexpected source height for backpack fix")
    x = abs(V[:,0]-(lo[0]+hi[0])/2)/H
    y = (V[:,1]-(lo[1]+hi[1])/2)/H
    z = (V[:,2]-lo[2])/H
    # Source-specific rear protrusion measured from the original GLB:
    # rear bag roughly y/H +.04..+.136, |x/H| < .12, z/H .55.. .80.
    # Fade near torso/straps; do not change arms, neck, legs or front clothing.
    def smooth(t):
        t=np.clip(t,0.,1.)
        return t*t*(3.-2.*t)
    a = smooth((y-.035)/.04)*smooth((.135-x)/.04)*smooth((z-.535)/.045)*smooth((.83-z)/.045)
    core = a >= .999
    affected = a > .001
    if np.count_nonzero(core)<100 or np.count_nonzero(affected)>.25*len(V):
        raise RuntimeError("Backpack region is implausible; verify source orientation")
    spine=tpl.index["SKEL_Spine3"]
    names=np.asarray(tpl.names)
    arm_ids=np.array([i for i,n in enumerate(names) if any(t in n.lower() for t in ("clavicle","upperarm","forearm","hand","finger"))])
    before=float(np.sum(val[core]*np.isin(idx[core],arm_ids))/np.count_nonzero(core))
    I=idx.copy(); W=val.copy()
    # Blend original weights with rigid spine3. Merge duplicates and keep four
    # influences. Quantize to GTA's 1/255 steps while preserving unit sum.
    for row in np.flatnonzero(affected):
        d={}
        for j,w in zip(idx[row],val[row]):
            if w>0: d[int(j)]=d.get(int(j),0.)+float(w)*(1.-a[row])
        d[spine]=d.get(spine,0.)+float(a[row])
        best=sorted(d.items(), key=lambda t:(-t[1],t[0]))[:4]
        ids=np.asarray([j for j,w in best],dtype=np.int64)
        w=np.asarray([w for j,w in best]);w=w/w.sum()*255.
        q=np.floor(w).astype(int)
        for k in np.argsort(-(w-q))[:255-int(q.sum())]: q[k]+=1
        I[row]=0; W[row]=0
        I[row,:len(ids)]=ids; W[row,:len(ids)]=q/255.
    if not np.allclose(W.sum(1),1.,atol=.005):
        raise RuntimeError("Backpack correction invalid weight sum")
    if not np.array_equal(I[~affected],idx[~affected]) or not np.array_equal(W[~affected],val[~affected]):
        raise RuntimeError("Unintended change outside backpack")
    after=float(np.sum(W[core]*np.isin(I[core],arm_ids))/np.count_nonzero(core))
    if after>0.005: raise RuntimeError("Backpack core retains arm influence")
    return I,W,{"affected_vertices":int(affected.sum()),"rigid_core_vertices":int(core.sum()),"mean_core_arm_weight_before":before,"mean_core_arm_weight_after":after,"spine":"SKEL_Spine3","game_tested":False}
