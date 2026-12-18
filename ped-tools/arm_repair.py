"""Localized SipHung shoulder/arm repair. Geometry and skin in source space."""
import numpy as np

def edges(F):
    return np.unique(np.sort(np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]),axis=1),axis=0)

def smooth_skin(src,F,I,W,P,tpl,version):
    n=len(src)
    t=np.zeros(n)
    for sd in 'LR':
        for bn,r in [('UpperArm',.20),('Forearm',.10),('Hand',.075)]:
            p=P[tpl.index[f'SKEL_{sd}_{bn}'],:3,3]
            u=np.clip((r-np.linalg.norm(src-p,axis=1))/(r*.35),0,1)
            t=np.maximum(t,u)
    x=src[:,0]-(src.min(0)[0]+src.max(0)[0])*.5
    t*=np.clip((abs(x)-.10)/.05,0,1)
    ix=np.flatnonzero(t>0)
    E=edges(F)
    e=np.concatenate((E,E[:,::-1]))
    e=e[(t[e[:,0]]>0)]
    e=e[np.lexsort((e[:,1],e[:,0]))]
    rows, starts, degree=np.unique(e[:,0],return_index=True,return_counts=True)
    if not np.array_equal(rows,ix): raise RuntimeError('Unexpected isolated arm vertex')
    # Restrict the dense neighborhood matrix to bones present in the selected rows and their neighbors.
    near=np.unique(np.r_[ix,e[:,1]])
    used=np.unique(I[near][W[near]>0])
    U=np.zeros((len(near),len(used)))
    rr,jj=np.nonzero(W[near]>0)
    np.add.at(U,(rr,np.searchsorted(used,I[near][rr,jj])),W[near][rr,jj])
    row=np.searchsorted(near,ix)
    nb=np.searchsorted(near,e[:,1])
    blend=.75*t[ix,None]
    for _ in range({3:12,4:8}[version]):
        U[row]=U[row]*(1-blend)+np.add.reduceat(U[nb],starts,axis=0)/degree[:,None]*blend
    w=U[row]
    top=np.argsort(-w,axis=1,kind="stable")[:,:4]
    y=np.take_along_axis(w,top,axis=1)
    y*=255/y.sum(1,keepdims=True)
    q=np.floor(y).astype(np.int64)
    best=np.argsort(q-y,axis=1,kind="stable")
    np.put_along_axis(q,best,np.take_along_axis(q,best,axis=1)+(np.arange(4)<(255-q.sum(1))[:,None]),axis=1)
    i,val=I.copy(),W.copy()
    i[ix]=used[top]
    val[ix]=q/255.
    if not np.allclose(val.sum(1),1,atol=.005):raise RuntimeError('Invalid repaired weights')
    return i,val


def soft_zone(src,P,tpl, radii=(.20,.10,.085), cutoff=.11,fade=.045):
    t=np.zeros(len(src))
    for sd in 'LR':
        for bone,r in zip(('UpperArm','Forearm','Hand'),radii):
            p=P[tpl.index[f'SKEL_{sd}_{bone}'],:3,3]
            u=np.clip((r-np.linalg.norm(src-p,axis=1))/(r*.4),0,1)
            t=np.maximum(t,u*u*(3-2*u))
    x=src[:,0]-(src.min(0)[0]+src.max(0)[0])*0.5
    u=np.clip((abs(x)-cutoff)/fade,0,1)
    return t*u*u*(3-2*u)

def settle(src,V,E,P,tpl, N=48, lo=.68,hi=1.42, max_move=.018):
    w=soft_zone(src,P,tpl)
    e=np.linalg.norm(src[E[:,0]]-src[E[:,1]],axis=1)
    choose=(w[E].max(1)>0)&(e>.0005)
    E=E[choose]; e=e[choose]; i,j=E.T
    a,b=w[i],w[j]
    limit=w*max_move
    den=np.maximum(np.bincount(i,weights=a,minlength=len(src))+np.bincount(j,weights=b,minlength=len(src)),1)
    x=V.copy()
    for k in range(N):
        d=x[j]-x[i]; lengths=np.linalg.norm(d,axis=1); target=np.clip(lengths,e*lo,e*hi)
        f=(lengths-target)/np.maximum(lengths,1e-10)
        delta=f[:,None]*d
        step=np.stack([np.bincount(i,weights=a*delta[:,dim],minlength=len(src))-np.bincount(j,weights=b*delta[:,dim],minlength=len(src)) for dim in range(3)],axis=1)
        x+=step*(.70/den[:,None])
        dx=x-V
        x=V+dx*np.minimum(1,limit/np.maximum(1e-10,np.linalg.norm(dx,axis=1)))[:,None]
    return x

def assess(src, before, after, E, P, tpl):
    d0=np.linalg.norm(src[E[:,0]]-src[E[:,1]],axis=1)
    center=src[E].mean(1)
    report={}
    for side in 'LR':
        for name,r in [('UpperArm',.135),('Forearm',.085),('Hand',.065)]:
            sel=(np.linalg.norm(center-P[tpl.index[f'SKEL_{side}_{name}'],:3,3],axis=1)<r)&(d0>.0015)
            if np.sum(sel)<100: raise RuntimeError('Insufficient arm audit edges')
            p,q=E[sel].T
            estimates=[]
            for V in (before, after):
                a=np.linalg.norm(V[p]-V[q],axis=1)/d0[sel]
                estimates.append({'p99':float(np.quantile(a,.99)), 'edge_outliers':int(np.sum((a<.5)|(a>2)))})
            if name=='UpperArm' and (estimates[1]['p99']>1.65 or estimates[1]['edge_outliers']>max(2,estimates[0]['edge_outliers']*.2)):
                raise RuntimeError(f'Insufficient shoulder improvement: {side} {estimates}')
            if estimates[1]['edge_outliers']>max(2,estimates[0]['edge_outliers']):
                raise RuntimeError(f'Arm regression: {side} {name} {estimates}')
            report[f'{side}_{name}']={'before':estimates[0],'after':estimates[1]}
    move=np.linalg.norm(after-before,axis=1)
    if not np.isfinite(after).all() or move.max()>.035:
        raise RuntimeError('Unsafe rest mesh deformation')
    report['max_change_m']=float(move.max())
    report['game_tested']=False
    return report
