"""SharkPed V2: localized smooth geometry-only adjustment in original glTF axes."""
import json, struct, pathlib
import numpy as np

def smooth(v, lo, hi):
    t = np.clip((v-lo)/(hi-lo), 0., 1.)
    return t*t*(3.-2.*t)

def deform(p):
    x,y,z = p.T
    a = np.abs(x)
    upper = smooth(y,.24,.44)*(1.-smooth(y,.635,.715))
    shift = .026*smooth(a,0.,.235)*upper
    sleeve = smooth(a,.18,.30)*(1.-smooth(a,.43,.645))
    sleeve *= smooth(y,.39,.465)*(1.-smooth(y,.63,.69))
    center_y = np.interp(a,[.18,.25,.35,.45,.55,.645],[.555,.546,.550,.551,.554,.556])
    center_z = np.interp(a,[.18,.25,.35,.45,.55,.645],[-.020,-.028,-.034,-.043,-.046,-.045])
    return np.column_stack((x-np.sign(x)*shift,y-.18*sleeve*(y-center_y),z-.18*sleeve*(z-center_z)))

def prepare(source, dest, audit):
    source,dest,audit=map(pathlib.Path,(source,dest,audit))
    raw=source.read_bytes(); magic,version,total=struct.unpack_from('<4sII',raw)
    assert magic==b'glTF' and version==2 and total==len(raw)
    jlen,jtype=struct.unpack_from('<I4s',raw,12); assert jtype==b'JSON'
    doc=json.loads(raw[20:20+jlen]); bo=20+jlen
    blen,btype=struct.unpack_from('<I4s',raw,bo); assert btype==b'BIN\0' and bo+8+blen==len(raw)
    buf=bytearray(raw[bo+8:]); prim=doc['meshes'][0]['primitives'][0]
    assert len(doc['meshes'])==1 and len(doc['meshes'][0]['primitives'])==1
    def arr(i):
        ac=doc['accessors'][i]; v=doc['bufferViews'][ac['bufferView']]
        assert ac['componentType']==5126 and ac['type']=='VEC3' and v.get('byteStride',12)==12
        assert 'sparse' not in ac and v['buffer']==0
        return np.frombuffer(buf,dtype='<f4',count=ac['count']*3,offset=v.get('byteOffset',0)+ac.get('byteOffset',0)).reshape(-1,3),ac
    pos,pa=arr(prim['attributes']['POSITION']); normals,na=arr(prim['attributes']['NORMAL'])
    p=pos.astype(np.float64); q=deform(p)
    assert len(p)==448586 and np.allclose(p.min(0),[-.79806,-.952076,-.190085],atol=.001)
    eps=1e-5; js=[]
    for axis in range(3):
        d=np.zeros(3);d[axis]=eps
        js.append((deform(p+d)-deform(p-d))/(2*eps))
    a,b,c=js; det=np.einsum('ij,ij->i',a,np.cross(b,c)); assert det.min()>.4
    n=normals.astype(np.float64); nn=np.cross(b,c)*n[:,0,None]+np.cross(c,a)*n[:,1,None]+np.cross(a,b)*n[:,2,None]
    nn/=np.maximum(np.linalg.norm(nn,axis=1,keepdims=True),1e-12)
    assert np.isfinite(q).all() and np.isfinite(nn).all()
    pos[:]=q; normals[:]=nn
    for a,values in [(pa,pos),(na,normals)]:
        a['min']=values.min(0).tolist();a['max']=values.max(0).tolist()
    j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*((-len(j))%4)
    dest.write_bytes(struct.pack('<4sII',b'glTF',2,12+8+len(j)+8+len(buf))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(buf),b'BIN\0')+buf)
    def width(v,mask,axis): return float(np.ptp(v[mask,axis]))
    torso=(np.abs(p[:,0])<.225)&(p[:,1]>.48)&(p[:,1]<.63)
    head=p[:,1]>.72; legs=p[:,1]<.24; hand=np.abs(p[:,0])>.66
    report={'source_vertices':len(p),'shoulder_sample_width_before':width(p,torso,0),'shoulder_sample_width_after':width(q,torso,0),'head_max_displacement':float(np.max(np.abs((q-p)[head]))),'lower_body_max_displacement':float(np.max(np.abs((q-p)[legs]))),'hand_shape_max_displacement_after_translation':float(np.max(np.abs((q-p)[hand]-np.column_stack((-.026*np.sign(p[hand,0]),np.zeros(hand.sum()),np.zeros(hand.sum())))))),'min_jacobian_determinant':float(det.min()),'geometry_only':True,'texture_bytes_unchanged':True,'game_tested':False}
    assert report['head_max_displacement']==0 and report['lower_body_max_displacement']==0 and report['hand_shape_max_displacement_after_translation']<1e-6
    audit.write_text(json.dumps(report,indent=2));return report
