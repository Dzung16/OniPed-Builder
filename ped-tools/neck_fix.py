"""SipHungV4: source-specific head/neck rest correction and localized audits."""
import numpy as np
LOCKED={"SKEL_ROOT","SKEL_Pelvis","SKEL_Spine_Root","SKEL_Spine0","SKEL_Spine1",
        "SKEL_Spine2","SKEL_Spine3","SKEL_Neck_1","SKEL_Head"}

def coords(V):
    lo,hi=V.min(0),V.max(0); H=float(hi[2]-lo[2])
    return (V[:,0]-(lo[0]+hi[0])/2)/H,(V[:,2]-lo[2])/H,lo,H

def neck_markers(V,m):
    x,z,lo,H=coords(V)
    # Head starts above the high hoodie collar. Use the source cross sections,
    # not the outer collar silhouette, for the central joint positions.
    result={k:np.asarray(v,float).copy() for k,v in m.items()}
    xc=float((V[:,0].min()+V[:,0].max())/2)
    for key,level,half in (("neck",.855,.010),("head",.890,.009)):
        mask=(abs(x)<.035)&(abs(z-level)<half)
        if mask.sum()<30: raise RuntimeError("Insufficient neck/head section "+key)
        q=np.quantile(V[mask,1],[.10,.90])
        result[key]=np.array([xc,float(q.mean()),lo[2]+level*H])
    return result

def frames(fit,tpl):
    report={}
    for name in sorted(LOCKED):
        i=tpl.index[name]; P,G=fit.P_W[i],fit.G_W[i]
        d=G[:3,:3]@P[:3,:3].T
        angle=float(np.degrees(np.arccos(np.clip((np.trace(d)-1)/2,-1,1))))
        shift=float(np.linalg.norm(G[:3,3]-P[:3,3]))
        report[name]={"angle_deg":angle,"shift_m":shift}
        if angle>2 or shift>.015:raise RuntimeError("Core frame mismatch "+name+" "+str(report[name]))
    return report

def smooth(x):
    x=np.clip(x,0,1);return x*x*(3-2*x)

def clean_weights(V,I,W,tpl):
    x,z,lo,H=coords(V)
    idx,val=I.copy(),W.copy()
    names=tpl.names
    head=tpl.index["SKEL_Head"];neck=tpl.index["SKEL_Neck_1"];spine=tpl.index["SKEL_Spine3"]
    head_ok={head,neck}|{i for i,n in enumerate(names) if n.startswith(("FB_","FACIAL_"))}
    arms={i for i,n in enumerate(names) if any(t in n.lower() for t in ("clavicle","upperarm","forearm","hand","finger","armroll","arm_roll"))}
    # The head's core is fully above the collar. Preserve existing face weights;
    # fade correction toward the neck and do not change the outer shoulders.
    head_a=smooth((z-.865)/.025)*smooth((.075-abs(x))/.02)
    neck_a=smooth((z-.80)/.025)*smooth((.89-z)/.025)*smooth((.075-abs(x))/.025)
    changed=0; head_removed=0.; neck_removed=0.
    for r in np.flatnonzero((head_a>0)|(neck_a>0)):
        d={}
        for j,w in zip(I[r],W[r]):
            if w<=0:continue
            j=int(j);w=float(w); h=float(head_a[r]) if j not in head_ok else 0.
            n=float(neck_a[r])*(1-h) if j in arms else 0.
            d[j]=d.get(j,0.)+w*(1-h-n)
            d[head]=d.get(head,0.)+w*h
            dest=neck if z[r]>.853 else spine
            d[dest]=d.get(dest,0.)+w*n
            head_removed+=w*h;neck_removed+=w*n
        if not d: raise RuntimeError("Empty skin row")
        if all(abs(d.get(int(j),0)-float(w))<1e-10 for j,w in zip(I[r],W[r]) if w>0):continue
        pairs=sorted([(j,w) for j,w in d.items() if w>1e-10],key=lambda t:(-t[1],t[0]))[:4]
        w=np.array([w for _,w in pairs]); w=w/w.sum()*255
        q=np.floor(w).astype(int)
        for k in np.argsort(-(w-q))[:255-int(q.sum())]:q[k]+=1
        idx[r]=0;val[r]=0
        idx[r,:len(pairs)]=[j for j,_ in pairs];val[r,:len(pairs)]=q/255.
        changed+=1
    if not np.allclose(val.sum(1),1,atol=.005):raise RuntimeError("Invalid corrected weights")
    return idx,val,{"changed_vertices":changed,"head_remapped_weight_sum":head_removed,"neck_remapped_weight_sum":neck_removed}

def local_audit(V,X,F):
    if V.shape!=X.shape or not np.isfinite(X).all():raise RuntimeError("Invalid geometry correspondence")
    x,z,lo,H=coords(V)
    E=np.unique(np.sort(np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]),axis=1),axis=0)
    a=np.linalg.norm(V[E[:,0]]-V[E[:,1]],axis=1)
    b=np.linalg.norm(X[E[:,0]]-X[E[:,1]],axis=1)
    report={}
    for name,mask in {"head":(abs(x)<.065)&(z>.891),"neck_collar":(abs(x)<.075)&(z>.81)&(z<.89)}.items():
        if mask.sum()<100:raise RuntimeError("Insufficient audit region "+name)
        d=np.linalg.norm(X[mask]-V[mask],axis=1)
        sel=mask[E[:,0]]&mask[E[:,1]]&(a>.0015)
        if sel.sum()<100:raise RuntimeError("Insufficient edges "+name)
        ratio=b[sel]/a[sel]
        p95=float(np.quantile(d,.95)); stretch=float(np.quantile(ratio,.99)); severe=float(np.mean(ratio>2))
        report[name]={"displacement_p95_m":p95,"edge_stretch_p99":stretch,"edge_over_2_fraction":severe}
        if p95>.045*H or stretch>2.5 or severe>.025:raise RuntimeError("Local rest deformation "+name+" "+str(report[name]))
    return report
