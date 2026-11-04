"""Append immutable raw snapshots, retaining the legacy date filename first."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time


def write_raw_snapshot(directory: Path, stem: str, value: dict) -> Path:
    directory.mkdir(parents=True,exist_ok=True)
    body=(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    target=directory/(stem+'.json')
    if target.exists():
        if target.read_bytes()==body:return target
        digest=hashlib.sha256(body).hexdigest()[:12]
        for previous in directory.glob(stem+'_*_'+digest+'.json'):
            if previous.read_bytes()==body:return previous
        target=directory/(stem+'_'+str(time.time_ns())+'_'+digest+'.json')
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as handle:
            temporary=Path(handle.name);handle.write(body);handle.flush();os.fsync(handle.fileno())
        try:os.link(temporary,target)
        except FileExistsError:
            if target.read_bytes()!=body:raise RuntimeError('Concurrent raw snapshot conflict')
        return target
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)
