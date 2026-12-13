"""Midnight-specific front/back alignment checks and central-body weight correction."""
import numpy as np

LOCKED = {"SKEL_ROOT","SKEL_Pelvis","SKEL_Spine_Root","SKEL_Spine0",
          "SKEL_Spine1","SKEL_Spine2","SKEL_Spine3","SKEL_Neck_1","SKEL_Head",
          "SKEL_L_Clavicle","SKEL_R_Clavicle"}

def check_fit(fit,tpl):
    result={}
    for name in sorted(LOCKED):
        if name not in tpl.index:
            raise RuntimeError("Missing core bone "+name)
        i=tpl.index[name]
        P,G=fit.P_W[i],fit.G_W[i]
        delta=G[:3,:3] @ P[:3,:3].T
        angle=float(np.degrees(np.arccos(np.clip((np.trace(delta)-1)/2,-1,1))))
        shift=float(np.linalg.norm(G[:3,3]-P[:3,3]))
        result[name]={"angle_deg":angle,"shift_m":shift}
        if angle>1.0 or shift>.01:
            raise RuntimeError("Core rest frame changed: "+name+" "+str(result[name]))
    return result

def normalized(V):
    lo,hi=V.min(0),V.max(0)
    H=float(hi[2]-lo[2])
    return (V[:,0]-(lo[0]+hi[0])/2)/H,(V[:,1]-(lo[1]+hi[1])/2)/H,(V[:,2]-lo[2])/H,H

def central_weights(V,idx,val,tpl):
    x,y,z,H=normalized(V)
    I,W=idx.copy(),val.copy()
    names=tpl.names
    arm={i for i,n in enumerate(names) if any(t in n.lower() for t in ("clavicle","upperarm","forearm","hand","finger","armroll","arm_roll"))}
    head={i for i,n in enumerate(names) if n.startswith(("FB_","FACIAL_")) or n in ("SKEL_Head","SKEL_Neck_1")}
    # Central trunk is anatomically distinct from arms. Keep all existing
    # non-arm influence, remapping only erroneous arm weights there.
    trunk=(abs(x)<.085)&(z>.51)&(z<.76)
    hood=(abs(x)<.115)&(z>.855)
    changed=0
    for r in np.flatnonzero(trunk|hood):
        dst=tpl.index["SKEL_Head"] if hood[r] else tpl.index["SKEL_Spine3" if z[r]>.66 else "SKEL_Spine2"]
        d={}
        for j,w in zip(I[r],W[r]):
            if w<=0:continue
            j=int(j)
            if (hood[r] and j not in head) or (trunk[r] and j in arm):
                j=dst
            d[j]=d.get(j,0.)+float(w)
        if not d: raise RuntimeError("Empty central weight row")
        old={int(j):float(w) for j,w in zip(I[r],W[r]) if w>0}
        if d==old:continue
        a=sorted(d.items(),key=lambda t:(-t[1],t[0]))[:4]
        w=np.asarray([w for _,w in a]); w=w/w.sum()*255.
        q=np.floor(w).astype(int)
        for k in np.argsort(-(w-q))[:255-int(q.sum())]:q[k]+=1
        I[r]=0;W[r]=0
        I[r,:len(a)]=[j for j,w in a];W[r,:len(a)]=q/255.
        changed+=1
    if not np.allclose(W.sum(1),1,atol=.005):
        raise RuntimeError("Invalid weights after torso/hood correction")
    return I,W,{"central_changed_vertices":changed,"trunk_vertices":int(trunk.sum()),"hood_vertices":int(hood.sum())}

def facing_audit(source,result):
    if source.shape!=result.shape or not np.isfinite(result).all():
        raise RuntimeError("Rest geometry correspondence lost")
    x,y,z,H=normalized(source)
    # Source front = -Y, confirmed from textured original and foot direction.
    regions={"head":(abs(x)<.10)&(z>.865)&(z<.98),
             "torso":(abs(x)<.085)&(z>.59)&(z<.74),
             "lower_torso":(abs(x)<.085)&(z>.48)&(z<.55)}
    report={}
    for name,mask in regions.items():
        ids=np.flatnonzero(mask)
        if len(ids)<100:raise RuntimeError("Insufficient facing samples: "+name)
        q1,q2=np.quantile(y[ids],[.20,.80])
        front=ids[y[ids]<=q1];back=ids[y[ids]>=q2]
        a=source[front].mean(0)-source[back].mean(0)
        v=result[front].mean(0)-result[back].mean(0)
        cosine=float(a@v/max(np.linalg.norm(a)*np.linalg.norm(v),1e-12))
        depth_ratio=float(v[1]/a[1])
        move=np.linalg.norm(result[ids]-source[ids],axis=1)
        report[name]={"front_y_delta_source":float(a[1]),"front_y_delta_rest":float(v[1]),"direction_cosine":cosine,"depth_ratio":depth_ratio,"displacement_p95_m":float(np.quantile(move,.95))}
        if a[1]>=0 or v[1]>=0 or cosine<.80 or not .55<depth_ratio<1.6 or np.quantile(move,.95)>.10*H:
            raise RuntimeError("Front/back geometry audit failed: "+name+" "+str(report[name]))
    return report
