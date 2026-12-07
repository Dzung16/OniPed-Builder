"""Pack verified GEN8 ped assets into an experimental Story Mode DLC.
Uses Pack2SP's MIT RPF7 implementation, pinned separately by CI.
Does not modify any game archive or register the DLC in the game.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import xml.etree.ElementTree as ET
import sys

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--resource", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--packer", type=Path, required=True)
    p.add_argument("--name", default="dyza16ped")
    p.add_argument("--order", type=int, default=10)
    a = p.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,31}", a.name):
        raise ValueError("Invalid ped name")
    sys.path.insert(0, str(a.packer.resolve()))
    import rpf7
    name = a.name
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    loose = out / "loose_dlc"
    stream = loose / "x64" / "peds.rpf"
    meta_dir = loose / "common" / "data"
    stream.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)
    source_meta = a.resource / "peds.meta"
    names = [e.text.strip().lower() for e in ET.parse(source_meta).findall(".//InitDatas/Item/Name") if e.text]
    if names != [name]:
        raise ValueError(f"Metadata name mismatch: {names}")
    shutil.copy2(source_meta, meta_dir / "peds.meta")
    hashes = {}
    for ext in ("ydd", "yft", "ytd", "ymt"):
        src = a.resource / "stream" / f"{name}.{ext}"
        data = src.read_bytes()
        if len(data) < 16:
            raise ValueError(f"Truncated {src}")
        if ext != "ymt" and data[:4] != b"RSC7":
            raise ValueError(f"Not GEN8 RSC7: {src}")
        if ext == "ymt" and data[:4] not in (b"RSC7", b"PSIN"):
            raise ValueError(f"Unrecognized YMT signature: {data[:4]!r}")
        (stream / src.name).write_bytes(data)
        hashes[src.name] = hashlib.sha256(data).hexdigest()
    device = f"dlc_{name}"
    changeset = f"{name}_AUTOGEN"
    setup = ET.Element("SSetupData")
    for k,v in [("deviceName",device),("datFile","content.xml"),("timeStamp","00/00/0000 00:00:00"),("nameHash",name)]:
        ET.SubElement(setup,k).text=v
    group = ET.SubElement(ET.SubElement(setup,"contentChangeSetGroups"),"Item")
    ET.SubElement(group,"NameHash").text="GROUP_STARTUP"
    ET.SubElement(ET.SubElement(group,"ContentChangeSets"),"Item").text=changeset
    ET.SubElement(setup,"type").text="EXTRACONTENT_COMPAT_PACK"
    ET.SubElement(setup,"order",value=str(a.order))
    ET.ElementTree(setup).write(loose / "setup2.xml",encoding="utf-8",xml_declaration=True)
    root = ET.Element("CDataFileMgr__ContentsOfDataFileXml")
    for k in ("disabledFiles","includedXmlFiles","includedDataFiles"):
        ET.SubElement(root,k)
    files = ET.SubElement(root,"dataFiles")
    entries = [(f"{device}:/common/data/peds.meta","PED_METADATA_FILE"),(f"{device}:/%PLATFORM%/peds.rpf","RPF_FILE")]
    for path,kind in entries:
        item = ET.SubElement(files,"Item")
        ET.SubElement(item,"filename").text=path
        ET.SubElement(item,"fileType").text=kind
        ET.SubElement(item,"overlay",value="false")
        ET.SubElement(item,"disabled",value="true")
        ET.SubElement(item,"persistent",value=str(kind=="RPF_FILE").lower())
    change=ET.SubElement(ET.SubElement(root,"contentChangeSets"),"Item")
    ET.SubElement(change,"changeSetName").text=changeset
    ET.SubElement(change,"filesToDisable")
    enable=ET.SubElement(change,"filesToEnable")
    for path,_ in entries:
        ET.SubElement(enable,"Item").text=path
    for k in ("txdToLoad","txdToUnload","residentResources","unregisterResources"):
        ET.SubElement(change,k)
    ET.SubElement(root,"patchFiles")
    ET.ElementTree(root).write(loose/"content.xml",encoding="utf-8",xml_declaration=True)
    folder=out/name
    folder.mkdir(exist_ok=True)
    archive=folder/"dlc.rpf"
    rpf7.build_rpf(loose,archive)
    raw=archive.read_bytes()
    index={e.path.replace(chr(92),"/").strip("/"):e for e in rpf7.read_rpf(raw) if e.kind!="dir"}
    for required in ("setup2.xml","content.xml","common/data/peds.meta","x64/peds.rpf"):
        if required not in index:
            raise ValueError(f"RPF missing {required}")
    nested=rpf7.extract_entry_bytes(raw,index["x64/peds.rpf"])
    inner={e.path.replace(chr(92),"/").strip("/"):e for e in rpf7.read_rpf(nested) if e.kind!="dir"}
    if set(inner)!=set(hashes):
        raise ValueError(f"Nested RPF file mismatch: {list(inner)}")
    for filename in hashes:
        if inner[filename].kind!="resource" and filename.endswith((".ydd",".yft",".ytd")):
            raise ValueError(f"Expected resource entry: {filename}")
    (out/"dlclist_entry.txt").write_text(f"<Item>dlcpacks:/{name}/</Item>\n",encoding="utf-8")
    (out/"pack_report.json").write_text(json.dumps(dict(status="archive_structure_verified",game_tested=False,archive_sha256=hashlib.sha256(raw).hexdigest(),source_sha256=hashes,outer_entries=list(index),ped_entries=list(inner)),indent=2),encoding="utf-8")
    print("DLC archive structure verified. Game compatibility NOT established.")
if __name__=="__main__":
    main()
