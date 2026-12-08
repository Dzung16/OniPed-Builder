"""PufferPed V2 source-specific anatomical anchors; applied BEFORE fit and skin.
Measured from original front geometry; coordinates normalized to upright mesh H.
No source texture or geometry rewrite."""
import numpy as np

def corrected_landmarks(V, old):
    lo,hi=V.min(0),V.max(0); H=float(hi[2]-lo[2]); xc=float((lo[0]+hi[0])/2)
    if not (0.92 < (hi[0]-lo[0])/H < 1.03):
        raise ValueError("Unexpected Puffer V2 source proportions")
    m={k:np.array(v,float).copy() for k,v in old.items()}
    def section(x,z,half=.012):
        q=V[(abs(V[:,0]-x)<half*H)&(abs(V[:,2]-(lo[2]+z*H))<.055*H)]
        if len(q)<20: raise ValueError("Insufficient surface at joint section")
        a,b=np.quantile(q[:,1],[.05,.95])
        return (a+b)/2
    for side,sgn in [("L",1),("R",-1)]:
        for key,dx,z in [("shoulder",.107,.790),("elbow",.245,.789),("wrist",.386,.787)]:
            x=xc+sgn*dx*H
            m[side+"_"+key]=np.array([x,section(x,z),lo[2]+z*H])
        sh=m[side+"_shoulder"]
        m[side+"_clavicle"]=np.array([xc+sgn*.020*H,sh[1],lo[2]+.811*H])
    for key,z in [("chest",.720),("neck",.836),("head",.884)]:
        m[key]=np.array([xc,section(xc,z,.04),lo[2]+z*H])
    return m

def audit_rest(G, tpl, height):
    pos={name:G[tpl.index[name],:3,3] for name in tpl.names}
    d=lambda a,b:float(np.linalg.norm(pos[a]-pos[b]))
    width=d("SKEL_L_UpperArm","SKEL_R_UpperArm")
    if not (.17*height < width < .29*height):
        raise RuntimeError("GTA rest shoulder width still abnormal: "+str(width))
    result={"shoulder_width":width,"height":float(height)}
    for side in ("L","R"):
        p="SKEL_"+side+"_"
        lengths=[d(p+"Clavicle",p+"UpperArm"),d(p+"UpperArm",p+"Forearm"),d(p+"Forearm",p+"Hand")]
        if not (.06*height<lengths[0]<.15*height and all(.10*height<x<.19*height for x in lengths[1:])):
            raise RuntimeError("Abnormal fitted arm segment lengths: "+str(lengths))
        result[side]=lengths
    return result

def synthetic_idle(V,F,idx,val,G,tpl):
    # Synthetic arm lowering, not a real game YCD. Rebuild descendants from
    # parent-relative transforms, then exercise the actual exported skin weights.
    from muto_ped_rig.core.fit import rot_between
    from muto_ped_rig.core.skeleton import lbs
    Q=np.empty_like(G)
    for b in tpl.order:
        p=tpl.parents[b]
        Q[b]=G[b] if p<0 else Q[p] @ np.linalg.inv(G[p]) @ G[b]
        name=tpl.names[b]
        for side,sgn in (("L",1),("R",-1)):
            if name=="SKEL_"+side+"_UpperArm":
                child=tpl.index["SKEL_"+side+"_Forearm"]; desired=np.array([sgn*.12,0.,-1.])
            elif name=="SKEL_"+side+"_Forearm":
                child=tpl.index["SKEL_"+side+"_Hand"]; desired=np.array([sgn*.07,-.18,-1.])
            else: continue
            v=Q[b,:3,:3] @ (np.linalg.inv(G[b])@G[child])[:3,3]
            R=rot_between(v,desired)
            Q[b,:3,:3]=R@Q[b,:3,:3]
    X=lbs(V,idx,val,Q@np.linalg.inv(G))
    if not np.isfinite(X).all(): raise RuntimeError("Nonfinite synthetic pose")
    E=np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]])
    a=np.linalg.norm(V[E[:,0]]-V[E[:,1]],axis=1)
    b=np.linalg.norm(X[E[:,0]]-X[E[:,1]],axis=1)
    ratio=b[a>.002]/a[a>.002]
    if not len(ratio): raise RuntimeError("No valid edges for pose check")
    severe=float(np.mean(ratio>3.0))
    if severe>.05: raise RuntimeError("Excessive skin stretch in synthetic idle: "+str(severe))
    return {"synthetic_only":True,"edge_ratio_p95":float(np.quantile(ratio,.95)),
            "edge_ratio_p99":float(np.quantile(ratio,.99)),"edge_ratio_over_3_fraction":severe}
