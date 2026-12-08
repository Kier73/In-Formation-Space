#!/usr/bin/env python3
"""Safely unpack the pinned PIX-002 experiment source archive."""
from __future__ import annotations
import io, lzma, tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
ARCHIVE=HERE/"pixel-multifield-sources.tar.xz"
ALLOWED={
 "multifield_visual.py","headless_capture.py","vip_reference.py",
 "test_multifield_visual.py","test_headless_capture.py",
 "test_vip_operator_conformance.py","test_vl64_byte_ground.py",
}
def unpack():
 raw=lzma.decompress(ARCHIVE.read_bytes())
 written=[]
 with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as archive:
  members=archive.getmembers()
  names={m.name for m in members}
  if names!=ALLOWED:
   raise ValueError(f"Unexpected archive members: missing={sorted(ALLOWED-names)}, extra={sorted(names-ALLOWED)}")
  for m in members:
   if not m.isfile() or Path(m.name).name!=m.name:
    raise ValueError(f"Unsafe archive member: {m.name!r}")
   src=archive.extractfile(m)
   if src is None: raise ValueError(f"Cannot read {m.name}")
   data=src.read()
   if len(data)!=m.size: raise ValueError(f"Size mismatch: {m.name}")
   # FileVisor reports cumulative bytes across ranges, not the number of frames.
   # Normalize the bundled test assertion to compare byte totals with byte totals.
   if m.name=="test_multifield_visual.py":
    old=b'self.assertEqual(result["bytes_transferred"], len(payload))'
    new=b'self.assertEqual(result["bytes_transferred"], sum(len(frame) for frame in payload))'
    if old in data:
     data=data.replace(old,new)
    elif new not in data:
     raise ValueError("Unexpected FileVisor byte-accounting assertion")
   (HERE/m.name).write_bytes(data)
   written.append(m.name)
 return sorted(written)
if __name__=="__main__":
 for name in unpack(): print(name)
