"""Source-space proportion correction for SipHung V3, leaving the core mesh fixed."""
import numpy as np

def angle(u,v):
    return float(np.degrees(np.arccos(np.clip(np.dot(u,v)/(np.linalg.norm(u)*np.linalg.norm(v)),-1,1))))

def correct(V,markers,tpl):
    m={k:np.asarray(v,dtype=float).copy() for k,v in markers.items()}
    lo=V.min(0); hi=V.max(0); H=float(hi[2]-lo[2]); cx=float((hi[0]+lo[0])/2)
    if not (.69<(hi[0]-lo[0])/H<.74):raise RuntimeError('Expected unmodified SipHung V3 source')
    report={}
    # The independently fitted right middle knuckle is the observed hand-axis outlier.
    # Near-symmetric neighboring knuckles and the unaffected left hand provide a local reference.
    rw=m["R_wrist"]; lw=m["L_wrist"]
    u=rw-m["R_elbow"]
    old=angle(u,m["R_f20"]-rw)
    mirror=(m["L_f20"]-lw)*[-1.,1.,1.]+rw
    adjacent=(m["R_f10"]+m["R_f30"])*.5
    middle=.72*mirror+.28*adjacent
    if old>23. and np.linalg.norm(middle-m["R_f20"])<.035:
        m["R_f20"]=middle.copy()
    new=angle(u,m["R_f20"]-rw)
    if new>23. or (old>23. and new>old-4.): raise RuntimeError('Right knuckle repair did not align wrist axis')
    report["right_source_wrist_angle_deg"]={"before":old,"after_knuckle_alignment":new}
    Y=V.copy()
    for side,sign in (('L',1),('R',-1)):
        keys=[f"{side}_{k}" for k in ('shoulder','elbow','wrist')]
        src=np.stack([m[k] for k in keys])
        x=sign*(src[:,0]-cx)
        if not np.all(np.diff(x)>.07*H):raise RuntimeError('Invalid source arm anchor order')
        a,e,h=[tpl.index[f"SKEL_{side}_{bn}"] for bn in ('UpperArm','Forearm','Hand')]
        ref=np.linalg.norm(np.diff(tpl.pos[[a,e,h]],axis=0),axis=1)
        target=.95*H/1.8*ref
        off_plane=np.linalg.norm(np.diff(src[:,1:],axis=0),axis=1)
        old_seg=np.linalg.norm(np.diff(src,axis=0),axis=1)
        delta=np.sqrt(target**2-off_plane**2)-np.diff(x)
        if not np.all((delta>0)&(delta<.07*H)):raise RuntimeError('Unsafe arm proportion correction')
        def displacement(t):
            def s(v):
                v=np.clip(v,0.,1.); return v*v*(3.-2.*v)
            return sign*(delta[0]*s((t-x[0])/(x[1]-x[0]))+delta[1]*s((t-x[1])/(x[2]-x[1])))
        ok=sign*(V[:,0]-cx)>x[0]
        Y[ok,0]+=displacement(sign*(V[ok,0]-cx))
        for key in m:
            m[key][0]+=displacement(sign*(m[key][0]-cx))
        actual=np.linalg.norm(np.diff(np.stack([m[k] for k in keys]),axis=0),axis=1)
        if not np.allclose(target,actual,atol=1e-6):raise RuntimeError('Arm segment length target not applied')
        report[side]={"before_m":old_seg.tolist(),"target_m":target.tolist(),"actual_m":actual.tolist(),
                      "template_at_model_height_m":(ref*H/1.8).tolist()}
        hand=np.array([sign*(m[f"{side}_f{d}2"][0]-m[f"{side}_wrist"][0]) for d in (1,2,3,4)])
        if hand.min()<=.060*H/1.8:raise RuntimeError('Finger support moved inside forearm')
    if not np.array_equal(Y[:,1:],V[:,1:]) or not np.array_equal(Y[np.abs(V[:,0]-cx)<.10*H],V[np.abs(V[:,0]-cx)<.10*H]):
        raise RuntimeError('Proportion adjustment altered torso or vertical shape')
    report["game_tested"]=False
    return Y,m,report

def verify_rest(G,tpl,report):
    for side in ('L','R'):
        ids=[tpl.index[f'SKEL_{side}_{n}'] for n in ('UpperArm','Forearm','Hand','Finger20')]
        p=G[ids,:3,3]; lengths=np.linalg.norm(np.diff(p[:3],axis=0),axis=1)
        if not np.allclose(lengths,report[side]["target_m"],atol=.006):raise RuntimeError('Arm length changed during fit')
        bend=angle(p[2]-p[1],p[3]-p[2])
        if bend>48.:raise RuntimeError('GTA rest palm is over-angled')
        report[side].update(native_rest_m=lengths.tolist(),native_rest_palm_bend_deg=bend)
    return report
