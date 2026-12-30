"""Explicit development provisioning; never imported by the Project runtime.
Usage: python tools/setup_source_scan.py --git-exe ABSOLUTE_VERIFIED_GIT_PATH
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import urllib.request
import zipfile


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--git-exe',required=True)
    args=parser.parse_args();root=Path(__file__).resolve().parent.parent
    manifest=json.loads((root/'tools/source-scan-dependencies.json').read_text(encoding='utf-8'))
    target=root/'.source-scan-tools';target.mkdir(exist_ok=True)
    entries={}
    for name,record in manifest['tools'].items():
        data=urllib.request.urlopen(record['url'],timeout=30).read()
        if hashlib.sha256(data).hexdigest()!=record['archiveSha256']:raise ValueError('Archive digest mismatch')
        archive=zipfile.ZipFile(io.BytesIO(data));basename=name+'.exe'
        members=[n for n in archive.namelist() if Path(n).name==basename]
        if len(members)!=1:raise ValueError('Executable selection mismatch')
        raw=archive.read(members[0])
        if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError('Executable digest mismatch')
        path=target/basename;path.write_bytes(raw)
        entries[name]=dict(record,path=str(path))
        notice=record['notice'];license_bytes=urllib.request.urlopen(notice['url'],timeout=30).read()
        if hashlib.sha256(license_bytes).hexdigest()!=notice['sha256']:raise ValueError('Notice digest mismatch')
        (target/(name+'-LICENSE')).write_bytes(license_bytes)
        # Preserve upstream notices included in the selected archive.
        for member in archive.namelist():
            if Path(member).name.upper().startswith(('LICENSE','COPYING','NOTICE')):
                (target/(name+'-'+Path(member).name)).write_bytes(archive.read(member))
    git=Path(args.git_exe)
    if not git.is_absolute() or not git.is_file():raise ValueError('Explicit Git executable required')
    if git.parent.name.lower()!='bin' or git.parent.parent.name.lower() not in ('mingw64','mingw32'):
        raise ValueError('Select Git for Windows mingw64/bin/git.exe engine, not cmd/bin launcher')
    entries['git']=dict(path=str(git),sha256=hashlib.sha256(git.read_bytes()).hexdigest(),
        version=subprocess.check_output([str(git),'--version'],timeout=2).decode().strip())
    output=target/'lock.json';temp=target/'lock.pending'
    temp.write_text(json.dumps(dict(version=1,tools=entries),indent=2)+'\n',encoding='utf-8')
    temp.replace(output)
    print('Pinned tools provisioned. Target untouched. This is not deployment approval.')


if __name__=='__main__':main()
