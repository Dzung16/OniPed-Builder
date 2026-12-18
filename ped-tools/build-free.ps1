. (Join-Path $PSScriptRoot 'native-process.ps1')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# Check source
New-Item -ItemType Directory -Force ped-output | Out-Null
# Lossless source archive reassembly.
$archive = Join-Path (Get-Location).Path 'ped-input/SipHungV3_Input.zip'
$parts = @(Get-ChildItem -Path ped-input -Filter 'SipHungV3_Input.part*' | Sort-Object Name)
if ($parts.Count -ne 8) { throw 'Missing source chunks' }
$dst = [System.IO.File]::Create($archive)
try {
  foreach ($part in $parts) {
    $srcPart = [System.IO.File]::OpenRead($part.FullName)
    try { $srcPart.CopyTo($dst) } finally { $srcPart.Dispose() }
  }
} finally { $dst.Dispose() }
if (!(Test-Path -LiteralPath $archive -PathType Leaf)) { throw 'Source ZIP reassembly failed' }
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne '166CF6C6AA6CF2FE5727239CD85C3AD8FD048CDFECFBCDF924209A0DAED4A023') { throw 'Input ZIP checksum mismatch' }
Expand-Archive -LiteralPath $archive -DestinationPath ped-input -Force
if (!(Test-Path ped-input/SipHungV3.glb)) { throw "Input archive missing SipHungV3.glb" }
$sourceHash = (Get-FileHash ped-input/SipHungV3.glb -Algorithm SHA256).Hash
if ($sourceHash -ne 'C76D6C5384073DC640EFF92B94FFBD2437AECE9560D01F395295C9B61CE96726') { throw 'Source GLB checksum mismatch' }
Write-Host "Input SHA256: $sourceHash"

# Install pinned tools
$ErrorActionPreference = 'Stop'
$env:TEMP
$root = Join-Path $env:TEMP 'dyzaped'
New-Item -ItemType Directory -Force $root | Out-Null
$zip = Join-Path $root 'blender.zip'
Invoke-WebRequest 'https://download.blender.org/release/Blender4.5/blender-4.5.3-windows-x64.zip' -OutFile $zip
Expand-Archive $zip -DestinationPath $root -Force
$bl = (Get-ChildItem $root -Recurse -Filter blender.exe | Select-Object -First 1).FullName
if (!$bl) { throw 'Blender not found' }
$env:BLENDER_EXE = $bl
$addons = Join-Path $root 'addons'
New-Item -ItemType Directory -Force $addons | Out-Null
Invoke-PedGit -GitArgs @('clone','--depth','1','--branch','v2.9.1','https://github.com/Sollumz/Sollumz.git',(Join-Path $addons 'Sollumz'))
Invoke-PedGit -GitArgs @('clone','--depth','1','--branch','v0.3.2','https://github.com/B7Kompirine/muto-ped-rig.git',(Join-Path $addons 'muto_ped_rig'))
$env:PED_ADDONS = $addons
$env:BLENDER_USER_SCRIPTS = $root
$env:CI = "true"

# Fit skeleton, skin and export Legacy assets
@'
import os, sys, json, pathlib, traceback
import bpy, addon_utils
out = pathlib.Path("ped-output").resolve()
src = pathlib.Path("ped-input/SipHungV3.glb").resolve()
sys.path.insert(0, os.environ["PED_ADDONS"])
try:
    print("STAGE: enable Sollumz", flush=True)
    addon_utils.enable("Sollumz", default_set=True, handle_error=lambda *args: traceback.print_exc())
    from Sollumz import dependencies
    if not dependencies.IS_SZIO_NATIVE_AVAILABLE:
        raise RuntimeError("Native PyMateria dependency unavailable")
    print("STAGE: register Muto Ped Rig", flush=True)
    import muto_ped_rig
    muto_ped_rig.register()
    # Preserve vanilla bone IDs explicitly. Automatic tags in the exported
    # GEN8 assets were incorrect (SKEL_L_Foot B18E rather than 3779).
    from muto_ped_rig.bl import sollumz_setup
    # Conservative matte material variant within upstream vanilla spec ranges.
    sollumz_setup.FLAT_SPEC = (0.31, 0.14, 0.41, 0.12)
    from muto_ped_rig.bl.batch_worker import run
    from muto_ped_rig.bl import batch_worker
    # V4: weld coincident glTF UV-split vertices before fitting/decimation.
    # UV data stays on face corners; no changes to original GLB or texture.
    import bmesh
    audit = []
    def topo(me):
        bm = bmesh.new()
        try:
            bm.from_mesh(me)
            return dict(vertices=len(bm.verts), faces=len(bm.faces), edges=len(bm.edges),
                        boundary=sum(e.is_boundary for e in bm.edges),
                        nonmanifold=sum(not e.is_manifold and not e.is_boundary for e in bm.edges))
        finally:
            bm.free()
    def log_mesh(stage, obj):
        rec = dict(stage=stage, name=obj.name, **topo(obj.data))
        audit.append(rec)
        (out / "topology_report.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
        print("TOPOLOGY", rec, flush=True)
        return rec
    def require_closed_enough(rec):
        if rec["boundary"] > max(32, int(rec["edges"] * 0.005)):
            raise RuntimeError("Excessive open edges at " + rec["stage"] + ": " + str(rec))
    original_import = batch_worker._import
    def optimized_import(src):
        original_import(src)
        # V6: restore native Muto settings before marker fitting, skin
        # transfer and GTA rest conversion, not a post-export byte patch.
        settings = bpy.context.scene.mpr
        settings.engine = "TRANSFER"
        settings.ref_body = "mp_m"
        settings.merge_roll = False
        settings.merge_mh = False
        settings.detail_fingers = True
        settings.hand_template = True
        (out / "rig_settings_siphungv3.json").write_text(json.dumps({
            "engine":settings.engine, "ref_body":settings.ref_body,
            "merge_roll":settings.merge_roll, "merge_mh":settings.merge_mh,
            "detail_fingers":settings.detail_fingers,
            "hand_template":settings.hand_template,
            "purpose":"retain full finger articulation and source-specific fitted proportions",
            "game_tested":False}, indent=2), encoding="utf-8")
        meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
        if len(meshes) != 1:
            raise RuntimeError("Expected single source mesh for SipHungV3")
        obj = meshes[0]
        if not obj.data.uv_layers:
            raise RuntimeError("Missing source UV")
        obj.data.calc_loop_triangles()
        total = len(obj.data.loop_triangles)
        log_mesh("imported", obj)
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.000005)
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            bm.to_mesh(obj.data)
        finally:
            bm.free()
        obj.data.update()
        require_closed_enough(log_mesh("welded", obj))
        obj.data.calc_loop_triangles()
        n = len(obj.data.loop_triangles)
        if n > 120000:
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            mod = obj.modifiers.new("Dyza16_Welded_Mobile_Decimate", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = 120000 / n
            mod.use_collapse_triangulate = True
            with bpy.context.temp_override(object=obj, active_object=obj):
                bpy.ops.object.modifier_apply(modifier=mod.name)
        if not obj.data.uv_layers:
            raise RuntimeError("UV lost after weld/decimate")
        obj.data.calc_loop_triangles()
        remaining = len(obj.data.loop_triangles)
        if not (1000 <= remaining <= 130000):
            raise RuntimeError("Unexpected triangle count: " + str(remaining))
        require_closed_enough(log_mesh("decimated", obj))
        (out / "geometry_report.json").write_text(json.dumps({"original_triangles":total,"optimized_triangles":remaining,"target":120000,"weld_before_rig":True}), encoding="utf-8")
    batch_worker._import = optimized_import
    original_hierarchy = sollumz_setup.build_hierarchy
    def checked_hierarchy(ped_name, meshes, *args, **kwargs):
        # Inspect the complete mesh after converting to GTA rest, before
        # the deliberate head/uppr/lowr partition creates component seams.
        for obj in meshes:
            require_closed_enough(log_mesh("GTA_rest_before_component_split", obj))
        return original_hierarchy(ped_name, meshes, *args, **kwargs)
    sollumz_setup.build_hierarchy = checked_hierarchy

    # Correct V3 arm lengths in source space before fitting and skin transfer.
    import math, struct, zlib, numpy as np
    from muto_ped_rig.bl import io as rig_io
    from muto_ped_rig.bl import ops as rig_ops
    from muto_ped_rig.core import markers as marker_map
    sys.path.insert(0, str(pathlib.Path("ped-tools").resolve()))
    from source_rig import corrected_landmarks, audit_rest, synthetic_idle
    from arm_repair import smooth_skin, settle, edges, assess
    from arm_probe import probe
    from arm_proportions import correct, verify_rest
    from facing_audit import check_facing, check_core_frames
    from muto_ped_rig.core.skeleton import lbs
    from neck_fix import LOCKED, neck_markers, frames, clean_weights, local_audit
    from muto_ped_rig.core.fit import NO_ROTATE
    source_pose_cache={}
    original_fit = rig_ops.fit_skeleton
    def corrected_fit(tpl, targets, *args, **kwargs):
        meshes = [o for o in bpy.context.scene.objects if o.type=="MESH" and not o.name.startswith("MPR_")]
        if len(meshes)!=1: raise RuntimeError("Expected one SipHungV3 mesh at fit stage")
        V,F,ranges=rig_io.meshes_to_numpy(meshes)
        before=rig_io.read_markers()
        after=neck_markers(V,corrected_landmarks(V,before))
        # Keep mesh-derived finger landmarks and regenerate hand registration
        # only if the old wrist was materially displaced.
        if any(np.linalg.norm(after[s+"_wrist"]-before[s+"_wrist"])>.035 for s in ("L","R")):
            from muto_ped_rig.core import autodetect
            after.update(autodetect.palm_markers(V,after,tpl,F,hand_reg=bpy.context.scene.mpr.hand_template))
        V,after,proportion_report=correct(V,after,tpl)
        rig_io.set_world_verts(ranges,V)
        rig_io.set_markers(after,bpy.context.scene.mpr.marker_size)
        bpy.context.view_layer.update()
        T=marker_map.expand_targets(tpl,after)
        kwargs=dict(kwargs)
        kwargs['no_rotate']=set(kwargs.get('no_rotate') or NO_ROTATE)|LOCKED
        fit=original_fit(tpl,T,*args,**kwargs)
        result=audit_rest(fit.G_W,tpl,float(np.ptp(V[:,2])))
        verify_rest(fit.G_W,tpl,proportion_report)
        (out/"arm_proportions_report.json").write_text(json.dumps(proportion_report,indent=2),encoding="utf-8")
        result['core_rotation_deg']=check_core_frames(fit,tpl)
        result['locked_core_frames']=frames(fit,tpl)
        (out/"marker_correction_report.json").write_text(json.dumps({
            "before":{k:v.tolist() for k,v in before.items()},
            "after":{k:np.asarray(v).tolist() for k,v in after.items()},
            "predicted_rest":result,"game_tested":False},indent=2),encoding="utf-8")
        return fit
    rig_ops.fit_skeleton=corrected_fit
    old_write_weights=rig_io.write_weights
    def audited_write_weights(ranges, raw_names, idx, val):
        arm=bpy.data.objects.get(rig_io.RIG_NAME)
        if arm is not None and arm.get("mpr_stage")=="P":
            meshes=[o for o,a,b in ranges]
            V,F,check_ranges=rig_io.meshes_to_numpy(meshes)
            if [(o.name,a,b) for o,a,b in check_ranges]!=[(o.name,a,b) for o,a,b in ranges]:
                raise RuntimeError("Source/rest vertex order mismatch")
            tpl=rig_io.template()
            fit,dev=rig_io.current_fit(arm,tpl)
            core=check_core_frames(fit,tpl)
            locked=frames(fit,tpl)
            idx,val,weight_report=clean_weights(V,idx,val,tpl)
            M=fit.repose_matrices()
            baseline=lbs(V,idx,val,M)
            idx,val=smooth_skin(V,F,idx,val,fit.P_W,tpl,3)
            source_pose_cache["arm_repair"]=(V.copy(),F.copy(),fit.P_W.copy(),baseline)
            X=lbs(V,idx,val,fit.repose_matrices())
            predicted=check_facing(V,X)
            local=local_audit(V,X,F)
            (out/"neck_fix_report.json").write_text(json.dumps({"core_frames":locked,"weights":weight_report,"predicted":local,"game_tested":False},indent=2),encoding="utf-8")
            source_pose_cache["V"]=V.copy()
            (out/"predicted_facing_report.json").write_text(json.dumps({"core_rotation_deg":core,"facing":predicted},indent=2),encoding="utf-8")
        return old_write_weights(ranges,raw_names,idx,val)
    rig_io.write_weights=audited_write_weights
    original_lbs=rig_ops.lbs
    def repair_repose(V,idx,val,M):
        X=original_lbs(V,idx,val,M)
        if "arm_repair" not in source_pose_cache:
            raise RuntimeError("Missing committed arm repair inputs")
        src,F,P,before=source_pose_cache["arm_repair"]
        if src.shape!=V.shape or not np.allclose(src,V,rtol=0,atol=1e-6):
            raise RuntimeError("Arm repair source no longer matches post-skin mesh")
        E=edges(F)
        X=settle(src,X,E,P,rig_io.template())
        ar=assess(src,before,X,E,P,rig_io.template())
        (out/"arm_rest_repair.json").write_text(json.dumps(ar,indent=2),encoding="utf-8")
        return X
    rig_ops.lbs=repair_repose
    old_hierarchy = sollumz_setup.build_hierarchy
    def audit_hands(ped_name, meshes, *args, **kwargs):
        arm = bpy.data.objects.get(rig_io.RIG_NAME)
        if arm is None or arm.get("mpr_stage") != "G":
            raise RuntimeError("Missing GTA rest skeleton")
        tpl = rig_io.template()
        V,F,ranges=rig_io.meshes_to_numpy(meshes)
        if "V" not in source_pose_cache: raise RuntimeError("Missing original-pose baseline")
        actual=check_facing(source_pose_cache["V"],V)
        local=local_audit(source_pose_cache["V"],V,F)
        (out/"actual_neck_report.json").write_text(json.dumps(local,indent=2),encoding="utf-8")
        (out/"actual_facing_report.json").write_text(json.dumps(actual,indent=2),encoding="utf-8")
        idx,val=rig_io.read_weights(ranges,rig_io.bone_raw_names(arm,tpl))
        if np.any(np.abs(val.sum(axis=1)-1)>0.005):
            raise RuntimeError("Invalid weights before export")
        counts={name:int(np.any((idx==i)&(val>0),axis=1).sum()) for i,name in enumerate(tpl.names) if name.startswith(("SKEL_L_Finger","SKEL_R_Finger"))}
        if not all(any(counts.get(f"SKEL_{side}_Finger{finger}{joint}",0)>0 for joint in range(3)) for side in ("L","R") for finger in range(5)):
            raise RuntimeError("At least one digit received no skin weights")
        G=rig_io.rig_world_matrices(arm,tpl)
        pose_report={"rest":audit_rest(G,tpl,1.80),"idle":synthetic_idle(V,F,idx,val,G,tpl),"game_tested":False}
        arm_motion=probe(V,F,idx,val,G,tpl)
        outliers=sum(d.get("over3",0)+d.get("under033",0) for d in arm_motion.values())
        if outliers>40: raise RuntimeError("Arm motion lost local stretch/compression improvement")
        if any(d.get("opposite_gt_0.02",0)>0 for d in arm_motion.values()):
            raise RuntimeError("Arm received opposite-side bone weights")
        (out/"arm_motion_repair.json").write_text(json.dumps({"motion":arm_motion,"outliers":outliers,"synthetic_only":True},indent=2),encoding="utf-8")
        (out/"pose_deformation_report.json").write_text(json.dumps(pose_report,indent=2),encoding="utf-8")
        # SipHungV3 source: diagnose shoulder/elbow/wrist geometry and actual skin influence
        # in GTA rest pose; record values for comparison without imposing a new rest pose.
        arm_tokens = ("clavicle", "upperarm", "forearm", "hand")
        segments = {}
        for bone in arm.data.bones:
            key = bone.name.casefold()
            if any(token in key for token in arm_tokens):
                head = arm.matrix_world @ bone.head_local
                tail = arm.matrix_world @ bone.tail_local
                segments[bone.name] = {"head_world":list(head), "tail_world":list(tail),
                                       "length":float((tail-head).length)}
        influence = {}
        for i, name in enumerate(tpl.names):
            if any(token in name.casefold() for token in arm_tokens):
                w = np.where(idx == i, val, 0).sum(axis=1)
                influence[name] = {"weighted_vertices":int((w>0).sum()),
                                   "weight_sum":float(w.sum()),"max_weight":float(w.max())}
        (out/"arm_rig_report.json").write_text(json.dumps(
            {"stage":"GTA_rest_before_component_split","segments":segments,
             "skin_influences":influence,"game_tested":False}, indent=2), encoding="utf-8")
        (out/"hand_weight_report.json").write_text(json.dumps({"finger_vertices":counts,"game_tested":False},indent=2))
        return old_hierarchy(ped_name,meshes,*args,**kwargs)
    sollumz_setup.build_hierarchy=audit_hands
    def native_skeleton(path):
        blob=path.read_bytes()
        if blob[:4]!=b"RSC7": raise RuntimeError("Expected RSC7: "+str(path))
        dec=zlib.decompressobj(-15);raw=dec.decompress(blob[16:])+dec.flush()
        if not dec.eof or dec.unused_data or dec.unconsumed_tail: raise RuntimeError("Incomplete resource "+str(path))
        pos=raw.find(b"SKEL_ROOT"+bytes([0]))
        if pos<0: raise RuntimeError("Missing skeleton root")
        ptr=struct.pack("<Q",0x50000000+pos);start=raw.find(ptr)
        if start<56 or raw.find(ptr,start+8)>=0: raise RuntimeError("Unsupported skeleton layout")
        bones={}
        for i in range(128):
            p=start+80*i
            n,flag,idx,tag,idx2=struct.unpack_from("<Q4H",raw,p)
            parent=struct.unpack_from("<h",raw,p-6)[0]
            if idx!=i or idx2!=i or not -1<=parent<i or not 0x50000000<=n<0x50000000+len(raw):
                raise RuntimeError("Invalid native bone record")
            name=raw[n-0x50000000:].split(bytes([0]),1)[0].decode("ascii")
            bones[name]=(tag,parent,flag,list(struct.unpack_from("<3f",raw,p-40)))
        if len(bones)!=128 or len({v[0] for v in bones.values()})!=128: raise RuntimeError("Duplicate bone")
        return bones
    template_path = pathlib.Path(muto_ped_rig.__file__).parent / "data" / "template_mp_m.json"
    template = json.loads(template_path.read_text(encoding="utf-8"))
    tags = {b["name"].casefold(): int(b["tag"]) for b in template["bones"]}
    flags = {b["name"].casefold(): b["flags"] for b in template["bones"]}
    original_export = sollumz_setup._export_armature
    def fixed_export(*args, **kwargs):
        arm = original_export(*args, **kwargs)
        seen = set()
        for bone in arm.data.bones:
            key = bone.name.casefold()
            if key not in tags:
                raise RuntimeError("Unknown exported bone: " + bone.name)
            p = bone.bone_properties
            p.manual_tag = tags[key]
            p.use_manual_tag = True
            # Restore channel flags lost when loading the template blend.
            # The previous native exports had only HAS_CHILD (0x1000)
            # on ordinary joints, without rotation channel flags.
            p.flags.clear()
            for flag_name in flags[key]:
                p.flags.add().name = flag_name
            if set(f.name for f in p.flags) != set(flags[key]):
                raise RuntimeError("Bone flags assignment failed: " + bone.name)
            if p.tag != tags[key]:
                raise RuntimeError("Bone tag assignment failed: " + bone.name)
            seen.add(key)
        if seen != set(tags):
            raise RuntimeError("Skeleton differs from reference: " + str(set(tags)-seen))
        print("Verified vanilla bone tags and animation flags:", arm.name, len(seen), flush=True)
        return arm
    sollumz_setup._export_armature = fixed_export
    print("STAGE: run model conversion", flush=True)
    report = run(dict(src=str(src), out=str(out), ped="siphungv3", rig="mp_m", mode="ADDON", tex="YTD", height="1.80"))
    if not (out / "hand_weight_report.json").is_file():
        raise RuntimeError("Hand weight audit did not run")
    if not report.get("ok"):
        raise RuntimeError("Muto batch failed: " + json.dumps(report))
    res = out / "mpr_siphungv3"
    for ext in ("ydd", "yft", "ytd", "ymt"):
        p = res / "stream" / ("siphungv3." + ext)
        if not p.is_file() or p.stat().st_size < 16:
            raise RuntimeError("Missing/invalid: " + str(p))
        with p.open("rb") as f:
            magic = f.read(4)
        if ext != "ymt" and magic != b"RSC7":
            raise RuntimeError("Not a Legacy RSC7 resource: " + str(p))
    if not (res / "peds.meta").is_file():
        raise RuntimeError("Missing peds.meta")
    verified={ext:native_skeleton(res/"stream"/("siphungv3."+ext)) for ext in ("ydd","yft")}
    if verified["ydd"]!=verified["yft"]: raise RuntimeError("Native YDD/YFT skeleton mismatch")
    for side in ("L","R"):
        p="SKEL_"+side+"_"
        lengths=[float(np.linalg.norm(verified["yft"][p+k][3])) for k in ("UpperArm","Forearm","Hand")]
        if not (.108<lengths[0]<.27 and all(.135<x<.36 for x in lengths[1:])):
            raise RuntimeError("Native export still has abnormal arm proportions: "+str(lengths))

    for ext in ("ytd","ymt"):
        blob=(res/"stream"/("siphungv3."+ext)).read_bytes()
        if blob[:4]==b"RSC7":
            dec=zlib.decompressobj(-15);dec.decompress(blob[16:]);dec.flush()
            if not dec.eof or dec.unused_data or dec.unconsumed_tail: raise RuntimeError("Incomplete "+ext)
    (out/"native_skeleton_verification.json").write_text(json.dumps({"bones":verified["ydd"],"game_tested":False},indent=2))
    print("Native skeleton match and compression verified",flush=True)
except Exception:
    (out / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
    raise
'@ | Set-Content -Encoding utf8 ped_build.py
# Windows PowerShell 5.1 treats redirected native stderr as a
# NativeCommandError under ErrorActionPreference=Stop. Capture each
# stream directly, without a PowerShell pipeline, and check process exit.
$stdout = Join-Path (Resolve-Path ped-output).Path 'blender-stdout.log'
$stderr = Join-Path (Resolve-Path ped-output).Path 'blender-stderr.log'
$proc = Start-Process -FilePath $env:BLENDER_EXE -ArgumentList @('-b','--factory-startup','--python-exit-code','1','--python','ped_build.py') -WorkingDirectory (Get-Location).Path -RedirectStandardOutput $stdout -RedirectStandardError $stderr -NoNewWindow -PassThru
$clock = [Diagnostics.Stopwatch]::StartNew()
while (!$proc.WaitForExit(15000)) {
    Write-Host ("Blender running: {0:N0}s" -f $clock.Elapsed.TotalSeconds)
    if ($clock.Elapsed.TotalMinutes -gt 30) {
        $proc.Kill()
        $proc.WaitForExit()
        Write-Warning 'Blender timed out'
        break
    }
}
$proc.WaitForExit()
$exitCode = $proc.ExitCode
Write-Host "Blender exit code: $exitCode"
Write-Host '--- Blender stdout ---'
Get-Content -LiteralPath $stdout
Write-Host '--- Blender stderr ---'
Get-Content -LiteralPath $stderr
@("Blender exit code: $exitCode", '--- stdout ---') + @(Get-Content -LiteralPath $stdout) + @('--- stderr ---') + @(Get-Content -LiteralPath $stderr) | Set-Content -Encoding utf8 ped-output/build.log
if (Test-Path ped-output/failure.txt) { Get-Content ped-output/failure.txt }
if (Test-Path ped-output/batch_report.json) { Get-Content ped-output/batch_report.json }
if ($exitCode -ne 0) { exit $exitCode }
if (!(Test-Path ped-output/batch_report.json)) { throw 'Blender exited without a batch report' }
$report = Get-Content ped-output/batch_report.json -Raw | ConvertFrom-Json
if (!$report.ok) { throw 'Blender reported unsuccessful conversion' }

# Pack Story Mode DLC and verify nested archive
$py = Get-ChildItem (Split-Path $env:BLENDER_EXE) -Recurse -Filter python.exe | Select-Object -First 1
if (!$py) { throw 'Bundled Python not found' }
$packer = Join-Path $env:TEMP 'Pack2SP'
Invoke-PedGit -GitArgs @('clone','https://github.com/enart2000/Pack2SP.git',$packer)
Invoke-PedGit -GitArgs @('-C',$packer,'checkout','89de76d39eaf2da983b41f27ae3978c5364f2a32')
& $py.FullName ped-tools/pack_story.py --resource ped-output/mpr_siphungv3 --output ped-output/story --packer $packer --name siphungv3 --order 47
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path (Join-Path $packer 'LICENSE')) { Copy-Item (Join-Path $packer 'LICENSE') ped-output/story/Pack2SP-LICENSE.txt }
