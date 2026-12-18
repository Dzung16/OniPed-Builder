import json, sys, numpy as np
from muto_ped_rig.core.fit import axis_angle, rot_between
from muto_ped_rig.core.skeleton import lbs

def probe(V,F,idx,val,G,tpl):
    Gi=np.linalg.inv(G)
    E=np.unique(np.sort(np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]),axis=1), axis=0)
    L=np.linalg.norm(V[E[:,0]]-V[E[:,1]],axis=1)
    keep=L>.002
    E,L=E[keep],L[keep]
    C=V[E].mean(axis=1)
    res={}
    for side,sgn in [('L',1),('R',-1)]:
        arm,fore,hand=[tpl.index[f'SKEL_{side}_{n}'] for n in ('UpperArm','Forearm','Hand')]
        other=[i for i,n in enumerate(tpl.names) if n.startswith(('SKEL_R_','RB_R_','MH_R_') if side=='L' else ('SKEL_L_','RB_L_','MH_L_'))]
        # Exclude central trunk from neighbor masks by limiting both radius and signed span.
        P=G[[arm,fore,hand],:3,3]
        span=P[2]-P[0]; span/=np.linalg.norm(span)
        radii=[.115,.083,.064]
        masks={}
        for j,(rg,r) in enumerate(zip(('shoulder','elbow','wrist'),radii)):
            dist=np.linalg.norm((C-P[j]),axis=1)
            masks[rg] = (dist<r)&(((C-P[0])@span)>-.055)
            v=np.unique(E[masks[rg]])
            cross=np.where(np.isin(idx[v],other),val[v],0.).sum(axis=1)
            res[f'{side}/{rg}/weights']={'opposite_gt_0.02':int((cross>.02).sum()),'vertices':len(v)}
        for label in ('lower','flex90','twist60','twist-60','wrist35','wrist-35'):
            Q=np.empty_like(G)
            for b in tpl.order:
                p=tpl.parents[b]
                Q[b]=G[b] if p<0 else Q[p]@Gi[p]@G[b]
                if b==arm:
                    u=Q[b,:3,:3]@(Gi[b]@G[fore])[:3,3]
                    Q[b,:3,:3]=rot_between(u,np.array([sgn*.15,0.,-1.]))@Q[b,:3,:3]
                if b==fore:
                    u=Q[b,:3,:3]@(Gi[b]@G[hand])[:3,3]
                    tgt=np.array([sgn*.10,-1.,-.15]) if label!='lower' else np.array([sgn*.07,-.18,-1.])
                    Q[b,:3,:3]=rot_between(u,tgt)@Q[b,:3,:3]
                    if label.startswith('twist'):
                        Q[b,:3,:3]=axis_angle(tgt/np.linalg.norm(tgt),np.deg2rad(int(label[5:])))@Q[b,:3,:3]
                if b==hand and label.startswith('wrist'):
                    fore_axis=Q[fore,:3,:3]@(Gi[fore]@G[hand])[:3,3]
                    ax=np.cross(fore_axis,np.array([0.,0.,1.]))
                    Q[b,:3,:3]=axis_angle(ax/np.linalg.norm(ax),np.deg2rad(int(label[5:])))@Q[b,:3,:3]
            X=lbs(V,idx,val,Q@Gi)
            ratio=np.linalg.norm(X[E[:,0]]-X[E[:,1]],axis=1)/L
            for rg,m in masks.items():
                a=ratio[m]
                res[f'{side}/{rg}/{label}']=dict(n=len(a),p05=round(float(np.quantile(a,.05)),3),p95=round(float(np.quantile(a,.95)),3),p99=round(float(np.quantile(a,.99)),3),over3=int((a>3).sum()),under033=int((a<.33).sum()))
    return res

