"""Stage an explicitly selected Source Available preview tree for local review."""

from argparse import ArgumentParser
from hashlib import file_digest
from json import dumps
from pathlib import Path, PurePosixPath
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MODE_FILE = 'kmad_core/project_runtime_paths.py'
RELEASE_FILE = 'preview-source-release.json'
MANIFEST = 'preview-source-inventory.json'
TERMS = ('PREVIEW_LICENSE.ja.txt', 'PREVIEW_LICENSE.en.txt')
RELEASE = {'schemaVersion': 1, 'expiresUtc': '2027-06-30T15:00:00Z', 'timeZone': 'Asia/Tokyo'}
INTERNAL = {'.git', '.venv', '.codex', '.agents', '.aws', '.kmad-instance',
            'review_tmp', 'node_modules', '__pycache__', 'launch_evidence_private'}


def select_source(name):
    relative = PurePosixPath(name)
    if (relative.as_posix() != name or relative.is_absolute() or '\\' in name or ':' in name
            or '..' in relative.parts or not relative.parts
            or any(part.casefold() in INTERNAL or part.casefold().endswith(('.kmad','.kmad.data')) for part in relative.parts)):
        raise ValueError(f'Unsafe public source entry: {name}')
    path = ROOT.joinpath(*relative.parts)
    for item in (path, *path.parents):
        if item == ROOT:
            break
        if item.is_symlink() or item.is_junction():
            raise ValueError(f'Linked public source entry: {name}')
    if not path.is_file():
        raise ValueError(f'Public source entry must be an existing ordinary file: {name}')
    return path


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def stage(destination, allowlist, terms, readme=None):
    names = [line.strip() for line in allowlist.read_text(encoding='utf-8-sig').splitlines()
             if line.strip() and not line.lstrip().startswith('#')]
    if len({name.casefold() for name in names}) != len(names) or MODE_FILE not in names:
        raise ValueError('The explicit source allowlist must include the runtime and contain no duplicates.')
    if {RELEASE_FILE, MANIFEST, *TERMS}.intersection(names):
        raise ValueError('The generated release files and approved license texts have dedicated inputs.')
    if ('README.md' in names) != (readme is not None):
        raise ValueError('List README.md and supply its reviewed public copy with --readme together.')
    if any(name.casefold() == 'readme.md' and name != 'README.md' for name in names):
        raise ValueError('Use the exact public README.md name.')
    files = {name: select_source(name) for name in names if name != 'README.md'}
    if readme is not None:
        if not readme.is_file() or readme.is_symlink() or not readme.read_text(encoding='utf-8-sig').strip():
            raise ValueError('The reviewed public README must be a nonempty regular UTF-8 file.')
        if readme.resolve() == (ROOT / 'README.md').resolve():
            raise ValueError('Supply the reviewed release README separately from the development README.')
        files['README.md'] = readme
    approved = [term.read_text(encoding='utf-8-sig') for term in terms]
    if not all(text.strip() for text in approved):
        raise ValueError('Both approved license texts are required.')
    mode = files[MODE_FILE].read_text(encoding='utf-8')
    if mode.count('\nPUBLIC_PREVIEW_SOURCE = False\n') != 1:
        raise ValueError('The source input must be the internal development tree.')
    revision = subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip()
    destination.mkdir()
    for name, src in files.items():
        out = destination/name
        out.parent.mkdir(parents=True,exist_ok=True)
        if name == MODE_FILE:
            out.write_text(mode.replace('\nPUBLIC_PREVIEW_SOURCE = False\n','\nPUBLIC_PREVIEW_SOURCE = True\n',1),
                           encoding='utf-8')
        else:
            shutil.copyfile(src,out)
    for name,text in zip(TERMS,approved):
        (destination/name).write_text(text,encoding='utf-8-sig')
    (destination/RELEASE_FILE).write_text(dumps(RELEASE,indent=2)+'\n',encoding='utf-8')
    inventory = {name: checksum(destination/name) for name in sorted([*names,*TERMS,RELEASE_FILE])}
    (destination/MANIFEST).write_text(dumps(dict(codeBase=revision,files=inventory),indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--allowlist',required=True,type=Path)
    parser.add_argument('--license-ja',required=True,type=Path)
    parser.add_argument('--license-en',required=True,type=Path)
    parser.add_argument('--readme', type=Path, help='Reviewed bilingual public README for the explicit README.md entry')
    args=parser.parse_args()
    stage(args.output.resolve(),args.allowlist.resolve(),[args.license_ja.resolve(),args.license_en.resolve()],args.readme)

