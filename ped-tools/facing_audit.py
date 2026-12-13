"""Audit source/rest facing, without changing the new character's geometry or weights."""
import numpy as np

def check_facing(source, result):
    if source.shape != result.shape or not np.isfinite(result).all():
        raise RuntimeError("Invalid source/rest correspondence")
    lo, hi=source.min(0), source.max(0)
    H=float(hi[2]-lo[2])
    x=(source[:,0]-(lo[0]+hi[0])/2)/H
    z=(source[:,2]-lo[2])/H
    report={}
    for name,mask in {"head":(abs(x)<.055)&(z>.875)&(z<.98),
                      "torso":(abs(x)<.07)&(z>.57)&(z<.72)}.items():
        ids=np.flatnonzero(mask)
        if len(ids)<100: raise RuntimeError("Insufficient samples: "+name)
        q1,q2=np.quantile(source[ids,1],[.2,.8])
        front=ids[source[ids,1]<=q1]; rear=ids[source[ids,1]>=q2]
        a=source[front].mean(0)-source[rear].mean(0)
        b=result[front].mean(0)-result[rear].mean(0)
        cos=float(a@b/max(np.linalg.norm(a)*np.linalg.norm(b),1e-12))
        ratio=float(b[1]/a[1])
        report[name]={"direction_cosine":cos,"depth_ratio":ratio,"source_forward_y":float(a[1]),"rest_forward_y":float(b[1])}
        if a[1]>=0 or b[1]>=0 or cos<.7 or not .45<ratio<1.8:
            raise RuntimeError("Source/rest front-back check failed: "+name+" "+str(report[name]))
    return report

def check_core_frames(fit,tpl):
    report={}
    for name in ("SKEL_Spine1","SKEL_Spine2","SKEL_Spine3","SKEL_Neck_1","SKEL_Head"):
        i=tpl.index[name]
        delta=fit.G_W[i,:3,:3] @ fit.P_W[i,:3,:3].T
        angle=float(np.degrees(np.arccos(np.clip((np.trace(delta)-1)/2,-1,1))))
        report[name]=angle
        if angle>3: raise RuntimeError("Unexpected core rest rotation: "+name+" "+str(angle))
    return report

CORE_LOCK={"SKEL_ROOT","SKEL_Pelvis","SKEL_Spine_Root","SKEL_Spine0","SKEL_Spine1","SKEL_Spine2","SKEL_Spine3","SKEL_Neck_1","SKEL_Head"}

def local_neck_audit(V,X,F):
    if V.shape!=X.shape or not np.isfinite(X).all(): raise RuntimeError("Invalid source-rest mesh")
    lo,hi=V.min(0),V.max(0)
    H=float(hi[2]-lo[2])
    x=(V[:,0]-(lo[0]+hi[0])/2)/H
    z=(V[:,2]-lo[2])/H
    E=np.unique(np.sort(np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]),axis=1),axis=0)
    a=np.linalg.norm(V[E[:,0]]-V[E[:,1]],axis=1)
    b=np.linalg.norm(X[E[:,0]]-X[E[:,1]],axis=1)
    report={}
    for name,mask in {"head":(abs(x)<.055)&(z>.87),"neck":(abs(x)<.035)&(z>.83)&(z<.88)}.items():
        sel=mask[E[:,0]]&mask[E[:,1]]&(a>.0015)
        if mask.sum()<50 or sel.sum()<30:raise RuntimeError("Insufficient local mesh samples: "+name)
        d=np.linalg.norm(X[mask]-V[mask],axis=1)
        r=b[sel]/a[sel]
        p95=float(np.quantile(d,.95)); severe=float(np.mean(r>2))
        report[name]={"displacement_p95_m":p95,"edge_over_2_fraction":severe}
        if p95>.045*H or severe>.025: raise RuntimeError("Head/neck deformation: "+name+" "+str(report[name]))
    return report
