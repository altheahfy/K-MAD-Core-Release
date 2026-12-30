"""Prepare one offline Windows x64 installer in an isolated build directory."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from json import dumps, loads
from pathlib import Path, PurePosixPath
import csv
import os
import re
import shutil
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from preview_trial_guide import write_trial_guides


ROOT = Path(__file__).resolve().parents[1]
BUILDER = '26.18.1'
ELECTRON = '44.13.3'
PYTHON = '3.14.11'
PYTHON_SHA = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
ELECTRON_SHA = '0f3c0bc3c1b41eece303c88aa87755c7368b3394cba0d643079a45b4d5b23ced'
AST_SHA = '815abb95d923b4468dc5cae419b8e5af337de2622711cff51545539294114295'
AST_NOTICE_SHA = '81471889c77b2161a3e4dcdb1b2e6ca382e485766132d92d5fe1d7497e7dd2d9'
NSIS_SHA = 'f2b2b7726ac0d4e720dff52bfca11a5518d550fc75ed34a48dc47921527293f0'
LEGACY_EXE_SHA = 'f9d5314ebdb8e3064a25297e92c67be5db0ef6d491692d3c01955d373116a757'
LEGACY_UNINSTALLER_SHA = 'eac85c46abfbf5a64bb58878b5298259bbdb778c3f1dbc993bc51626836b9a43'
LEGACY_PAYLOAD_INVENTORY_SHA = 'f54a224dc0560498861ab09703e29762439722c51958c70df118291b19c705dc'
PREVIOUS_INVENTORY_SHA = '07fec4c5410173177a763655260b0f836cd7da9063dae1c3bccfd753294ecfb6'
TRIAL4_INVENTORY_SHA = '981a98ae94e87d1cdee70f1eeaa586a579cf1ced38272d4e2d8ccaf5d26cd0a6'
TRIAL6_INVENTORY_SHA = '728c9ffd1fe00d77b032a62f4ad3f5cb521e1e36b7be9b461de81e62dfbf5a25'
TRIAL8_INVENTORY_SHA = 'abc89814caf8b2722323b71e3d6fe0a3b1ac454aeb0b1d9bbf998e0e70b70b0c'
TRIAL9_INVENTORY_SHA = '5c3a8d440a92bf3d77b9f1d6a857e534b09c32def10c070d4b3a237168c2214a'
TRIAL5_INVENTORY_SHA = '23309196c1acd4df91d4727658ff47d2925789e8d60645f1fe202ec3828df037'
UNINSTALLER = 'Uninstall K-MAD-Core-Preview.exe'
GUIDES = ('CONNECT_AI.md', 'CONNECT_AI.en.md')
RULE_SET = 'governor-kmad/definition/standing-core-rule-set.json'
GIT = {
    'version': 'git version 2.56.1.windows.1.dirty',
    'archiveSha256': 'd23741a1bc1ef914cef238d8d6f2260663ec6bb2f3f6ac0528abeb64d2c3fbc6',
    'sha256': '4c630f4ea4fba64970b5fc1fb39eba07f3c589cd0b9a127a7cedb201f8b762bc',
    'releaseUrl': 'https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.1',
}


def sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def checked(path, expected):
    if sha(path) != expected:
        raise ValueError(f'Unexpected SHA-256 for {path.name}')
    return path


def json_file(path, data):
    path.write_text(dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def expand(path, destination):
    with ZipFile(path) as archive:
        for member in archive.infolist():
            name = PurePosixPath(member.filename)
            if name.is_absolute() or '..' in name.parts or ':' in member.filename or '\\' in member.filename:
                raise ValueError(f'Unexpected entry in {path.name}')
        archive.extractall(destination)


TRIAL13 = '0.1.0-preview.1.trial.13'
DXIL_REDIST_SHA = '2ae215743ca9c9c5ccfe4d53856e582c234a300a3186fc987c1d2bbe0738c50a'
WHEEL_METADATA = frozenset("""annotated_types-0.8.0.dist-info
anyio-4.15.1.dist-info
attrs-26.1.0.dist-info
cffi-2.1.1.dist-info
click-8.5.0.dist-info
cryptography-50.0.2.dist-info
h11-0.16.0.dist-info
httpcore2-2.16.0.dist-info
httpx2-2.16.0.dist-info
idna-3.20.dist-info
jsonschema-4.26.0.dist-info
jsonschema_specifications-2025.9.1.dist-info
mcp-2.3.0.dist-info
mcp_types-2.3.0.dist-info
opentelemetry_api-1.45.2.dist-info
pycparser-3.12.dist-info
pydantic-2.14.1.dist-info
pydantic_core-2.50.1.dist-info
pyjwt-2.15.1.dist-info
python_multipart-0.0.32.dist-info
pywin32-312.dist-info
referencing-0.37.0.dist-info
rpds_py-2026.9.1.dist-info
setuptools-84.2.1.dist-info
sse_starlette-3.6.0.dist-info
starlette-1.10.0.dist-info
truststore-0.10.5.dist-info
typing_extensions-4.16.0.dist-info
typing_inspection-0.4.4.dist-info
uvicorn-0.54.0.dist-info""".splitlines())
LAUNCHER_OWNERS = {
    "cffi-gen-src.exe": "cffi-2.1.1.dist-info",
    "httpx2.exe": "httpx2-2.16.0.dist-info",
    "idna.exe": "idna-3.20.dist-info",
    "jsonschema.exe": "jsonschema-4.26.0.dist-info",
    "mcp.exe": "mcp-2.3.0.dist-info",
    "pywin32_postinstall.exe": "pywin32-312.dist-info",
    "pywin32_testall.exe": "pywin32-312.dist-info",
    "uvicorn.exe": "uvicorn-0.54.0.dist-info"
}


def clean_wheel_metadata(site):
    """Strip build-location records and launchers from this staged wheel set."""
    metadata = {path.parent.name for path in site.glob('*.dist-info/direct_url.json')}
    launchers = {path.name for path in (site / 'bin').glob('*.exe')}
    if metadata != WHEEL_METADATA or launchers != LAUNCHER_OWNERS.keys():
        raise ValueError('The staged wheel inventory differs from the pinned distribution.')
    changes = []
    for owner in sorted(metadata):
        record = site / owner / 'RECORD'
        with record.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.reader(stream))
        drop = {owner + '/direct_url.json': record.parent / 'direct_url.json'}
        for name, metadata_owner in LAUNCHER_OWNERS.items():
            if owner == metadata_owner:
                drop['../../bin/' + name] = site / 'bin' / name
        if sorted(row[0] for row in rows if row[0] in drop) != sorted(drop):
            raise ValueError(f'Unexpected RECORD owners or duplicate rows in {owner}')
        if [row for row in rows if row[0] == owner + '/RECORD'] != [[owner + '/RECORD', '', '']]:
            raise ValueError(f'Invalid RECORD self entry in {owner}')
        changes.append((record, [row for row in rows if row[0] not in drop], drop))
    for record, kept, drop in changes:
        for path in drop.values():
            path.unlink()
        with record.open('w', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows(kept)


def stage_core(options, target):
    python = target / 'python'
    archives = options.assets
    expand(checked(archives / f'python-{PYTHON}-embed-amd64.zip', PYTHON_SHA), python)
    shutil.copytree(ROOT / 'kmad_core', target / 'kmad_core', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('CONNECT_AI.md', 'CONNECT_AI.en.md', 'REMOTE_MCP.md'):
        shutil.copyfile(ROOT / name, target / name)

    lock = loads(options.wheel_lock.read_text(encoding='utf-8'))
    if not isinstance(lock, dict) or not lock:
        raise ValueError('The wheel lock must list the selected filenames and their SHA-256 values')
    wheels = []
    for filename, checksum in sorted(lock.items()):
        if filename != Path(filename).name or not filename.endswith('.whl'):
            raise ValueError('The wheel lock must use ordinary wheel filenames')
        wheels.append(checked(options.wheels / filename, checksum))
    if ('opentelemetry_api-1.45.1-py3-none-any.whl' in lock or
            'opentelemetry_api-1.45.2-py3-none-any.whl' not in lock):
        raise ValueError('The B-I OpenTelemetry fix is missing from the wheel lock')
    subprocess.run([sys.executable, '-B', '-m', 'pip', 'install', '--no-index', '--no-deps', '--no-compile',
                    '--disable-pip-version-check', '--target', str(target / 'site-packages'),
                    *map(str, wheels)], check=True)
    if options.version == TRIAL13:
        clean_wheel_metadata(target / 'site-packages')
    (python / 'python314._pth').write_text('\n'.join((
        'python314.zip', '.', '..', r'..\site-packages', r'..\site-packages\win32',
        r'..\site-packages\win32\lib', r'..\site-packages\pywin32_system32', '')), encoding='ascii')
    # Common Work reads the canonical definition; the execution adapter also uses a packaged copy.
    canonical = ROOT / RULE_SET
    packaged_rules = target / 'kmad_core/data/standing-core-rule-set.json'
    if canonical.read_bytes() != packaged_rules.read_bytes():
        raise ValueError('The canonical and packaged Standing Core rules differ.')
    destination = target / RULE_SET
    destination.parent.mkdir(parents=True)
    shutil.copyfile(canonical, destination)
    subprocess.run([str(python / 'python.exe'), '-I', '-B', '-c',
                    'import kmad_core.project_preview, mcp, opentelemetry.trace, win32api; '
                    'from kmad_core.project_work import rule_set; assert len(rule_set()["rules"]) == 5'],
                   cwd=target, check=True)

    tools = target / '.source-scan-tools'
    tools.mkdir()
    deps = loads((ROOT / 'tools/source-scan-dependencies.json').read_text(encoding='utf-8'))['tools']
    rg = deps['rg']
    shutil.copyfile(checked(options.ripgrep / 'rg.exe', rg['sha256']), tools / 'rg.exe')
    shutil.copyfile(checked(options.ripgrep / 'rg-LICENSE', rg['notice']['sha256']), tools / 'rg-LICENSE')
    ast_archive = checked(archives / 'ast-grep-0.51.4-win-x64.zip', AST_SHA)
    with ZipFile(ast_archive) as archive:
        (tools / 'ast-grep.exe').write_bytes(archive.read('ast-grep.exe'))
    ast_notice = checked(archives / 'ast-grep-0.51.4-LICENSE', AST_NOTICE_SHA)
    shutil.copyfile(ast_notice, tools / 'ast-grep-LICENSE')
    json_file(tools / 'lock.json', {'version': 1, 'tools': {
        'rg': dict(rg, path='rg.exe'),
        'ast-grep': {'path': 'ast-grep.exe', 'version': '0.51.4', 'sha256': sha(tools / 'ast-grep.exe'),
                     'archiveSha256': AST_SHA, 'noticeSha256': sha(ast_notice),
                     'url': 'https://github.com/ast-grep/ast-grep/releases/tag/0.51.4'},
        'git': GIT,
    }})

    json_file(target / 'preview-release.json', {'schemaVersion': 1, 'expiresUtc': options.ends_utc,
                                                'timeZone': options.time_zone})
    licenses = target / 'notices'
    licenses.mkdir()
    copied = []
    for metadata in sorted((target / 'site-packages').glob('*.dist-info')):
        associated = [entry for entry in metadata.rglob('*') if entry.is_file() and (
            'licenses' in entry.relative_to(metadata).parts or
            entry.name.casefold().startswith(('license', 'notice', 'copying')))]
        for entry in associated:
            relative = Path(metadata.name) / entry.relative_to(metadata)
            output = licenses / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(entry, output)
            copied.append(relative.as_posix())
    notice = [
        'K-MAD-Core Preview — Third-party software / 第三者ソフトウェア',
        f'Electron {ELECTRON}: see LICENSE.electron.txt and LICENSES.chromium.html in the installation folder.',
        f'Python {PYTHON}: python/LICENSE.txt. / Pythonの許諾原文は python/LICENSE.txt。',
        'ripgrep 14.1.1: .source-scan-tools/rg-LICENSE',
        'ast-grep 0.51.4: .source-scan-tools/ast-grep-LICENSE',
        'PortableGit and Secure MCP Tunnel client are installed separately when needed.',
        'PortableGit と Secure MCP Tunnel client は必要時に別途導入します。',
        '', 'Third-party wheel notices / Python依存の表示', *('notices/' + path for path in copied), '',
    ]
    (target / 'THIRD_PARTY_NOTICES.txt').write_text('\n'.join(notice), encoding='utf-8')


def file_inventory(directory):
    return {path.relative_to(directory).as_posix(): sha(path)
            for path in sorted(directory.rglob('*')) if path.is_file()}


def compile_wizard(options, payload, icon):
    if options.nsis is None:
        raise ValueError('--nsis is required for an installer')
    if not options.public_source and (options.legacy is None or options.previous_inventory is None):
        raise ValueError('--legacy and --previous-inventory are required for an official installer')
    checked(options.nsis, NSIS_SHA)
    legacy = {}
    if options.legacy:
        legacy_name = 'K-MAD-Core-Preview-0.1.0-preview.1.trial.2-win-x64.exe'
        checked(options.legacy / 'out' / legacy_name, LEGACY_EXE_SHA)
        checked(options.legacy / 'inspection' / '$R0' / UNINSTALLER, LEGACY_UNINSTALLER_SHA)
        legacy = file_inventory(options.legacy / 'out/win-unpacked')
        if sha256(dumps(legacy, sort_keys=True).encode()).hexdigest() != LEGACY_PAYLOAD_INVENTORY_SHA:
            raise ValueError('The unpacked trial.2 files do not match the inventory from the earlier installer')
        legacy[UNINSTALLER] = LEGACY_UNINSTALLER_SHA
    shutil.copyfile(icon, payload / 'uninstallerIcon.ico')
    guard = options.output / 'guard'
    guard.mkdir()
    expand(checked(options.assets / f'python-{PYTHON}-embed-amd64.zip', PYTHON_SHA), guard / 'python')
    (guard / 'python/python314._pth').write_text('python314.zip\n.\n..\n', encoding='ascii')
    package = guard / 'kmad_core'
    package.mkdir()
    for name in ('__init__.py', 'draft_store.py', 'project_document.py', 'project_instance.py', 'project_preview.py',
                 'project_runtime_paths.py', 'preview_install_windows.py', 'project_preview_maintenance.py'):
        shutil.copyfile(ROOT / 'kmad_core' / name, package / name)
    manifest = guard / 'inventory.json'
    previous = {}
    if options.previous_inventory:
        previous = loads(checked(options.previous_inventory, PREVIOUS_INVENTORY_SHA).read_text(encoding='utf-8'))['current']
    trial4 = loads(checked(options.trial4_inventory, TRIAL4_INVENTORY_SHA).read_text(encoding='utf-8'))['current'] if options.trial4_inventory else {}
    trial6 = loads(checked(options.trial6_inventory, TRIAL6_INVENTORY_SHA).read_text(encoding='utf-8'))['current'] if options.trial6_inventory else {}
    trial8 = loads(checked(options.trial8_inventory, TRIAL8_INVENTORY_SHA).read_text(encoding='utf-8'))['current'] if options.trial8_inventory else {}
    trial9 = loads(checked(options.trial9_inventory, TRIAL9_INVENTORY_SHA).read_text(encoding='utf-8'))['current'] if options.trial9_inventory else {}
    trial5 = loads(checked(options.trial5_inventory, TRIAL5_INVENTORY_SHA).read_text(encoding='utf-8'))['current'] if options.trial5_inventory else {}
    json_file(manifest, {'version': options.version, 'current': file_inventory(payload), 'legacy': legacy,
                         'previous': previous, 'trial4': trial4, 'trial5': trial5, 'trial6': trial6, 'trial8': trial8, 'trial9': trial9})
    output = options.output / 'out' / f'K-MAD-Core-Preview-{options.version}-win-x64.exe'
    values = dict(OUTPUT=str(output), WINDOWS_VERSION=options.version.split('-')[0] + '.0',
                  PREVIEW_VERSION=options.version, ICON=str(icon), GUARD=guard.name,
                  PAYLOAD=str(payload.relative_to(options.output)))
    if options.license_en:
        for language in ('en','ja'):
            values['LICENSE_'+language.upper()] = str(options.output / 'core' / f'PREVIEW_LICENSE.{language}.txt')
    subprocess.run([str(options.nsis), '/NOCD', '/INPUTCHARSET', 'UTF8', '/V2', '/WX',
                    *(f'/D{name}={value}' for name, value in values.items()),
                    str(ROOT / 'tools/preview-installer.nsi')], cwd=options.output, check=True)
    return output, manifest


def source_provenance():
    exported = ROOT / 'preview-source-inventory.json'
    if (ROOT / 'preview-source-release.json').is_file():
        from prepare_public_preview_source import select_source
        inventory = loads(exported.read_text(encoding='utf-8'))
        if set(inventory) != {'codeBase', 'files'} or not re.fullmatch(r'[0-9a-f]{40}', inventory['codeBase']):
            raise ValueError('The published source inventory is malformed.')
        snapshot = sha256()
        for name in sorted(inventory['files']):
            snapshot.update(name.encode('utf-8') + b'\0' + bytes.fromhex(sha(select_source(name))))
        return {'codeBase': inventory['codeBase'], 'worktreeDeltaSha256': snapshot.hexdigest()}

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT)

    source_paths = ('kmad_core', 'electron-matrix-viewer', *GUIDES, 'REMOTE_MCP.md', 'tools', RULE_SET)
    snapshot = sha256(git('diff', '--binary', 'HEAD', '--', *source_paths))
    for filename in git('ls-files', '-z', '--others', '--exclude-standard', '--', *source_paths).split(b'\0'):
        if filename:
            snapshot.update(filename + b'\0' + bytes.fromhex(sha(ROOT / os.fsdecode(filename))))
    return {'codeBase': git('rev-parse', 'HEAD').decode().strip(), 'worktreeDeltaSha256': snapshot.hexdigest()}


def write_bundle(options, installer, manifest, core, provenance):
    zip_path = installer.with_suffix('.zip')
    start = options.output / 'START_HERE.txt'
    start.write_text(
        'K-MAD-Core Preview\n\n'
        '取得元の案内を使ってZIPと展開したEXEを照合してください。照合できたEXEを通常起動し、'
        '導入後はスタートメニューの K-MAD-Core-Preview を開きます。\n'
        'CoreのFileメニューで目的のProjectを作成または開き、CONNECT_AI.md を案内役のAIに読ませます。'
        '接続するAIと役割を伝え、いま必要な一手と完了の目印を聞いてください。'
        'Coreのヘルプからガイドの場所を開いたり、初回案内をコピーしたりできます。\n\n'
        'Verify the downloaded ZIP and extracted EXE using the instructions where you obtained this bundle. '
        'Run the verified installer normally, then open K-MAD-Core-Preview from Start.\n'
        'Create or open the intended Project from File in Core. Have your assisting AI read CONNECT_AI.en.md. '
        'Give it the AI name and role and ask for the current meaningful step and a sign of success. '
        'Core Help can open the guide folder or copy first-time instructions.\n', encoding='utf-8')
    members = {entry.name: entry for entry in (installer, start, *[core / guide for guide in GUIDES])}
    if options.version == TRIAL13:
        with start.open('a', encoding='utf-8') as guide:
            guide.write(f'\n内包EXE / Included installer: {installer.name}\n'
                        f'{installer.stat().st_size} bytes · SHA-256: {sha(installer)}\n'
                        '利用条件・Microsoft別紙 / Terms including the Microsoft addendum: '
                        'PREVIEW_LICENSE.ja.txt · PREVIEW_LICENSE.en.txt\n')
        for lang in ('ja', 'en'):
            terms = core / f'PREVIEW_LICENSE.{lang}.txt'
            members[terms.name] = terms
    expected = {name: sha(path) for name, path in members.items()}
    temporary = zip_path.with_suffix('.zip.part')
    with ZipFile(temporary, 'w') as archive:
        for name, entry in members.items():
            archive.write(entry, name, compress_type=ZIP_STORED if entry == installer else ZIP_DEFLATED)
    with ZipFile(temporary) as archive:
        if archive.namelist() != list(members) or any(member.is_dir() for member in archive.infolist()):
            raise ValueError('Unexpected ZIP inventory')
        for name, checksum in expected.items():
            with archive.open(name) as stream:
                if file_digest(stream, 'sha256').hexdigest() != checksum:
                    raise ValueError(f'ZIP readback differs from source: {name}')
    for name in GUIDES:
        checked(installer.parent / 'win-unpacked/resources/core' / name, expected[name])
    temporary.replace(zip_path)
    artifacts = {'exe': {'name': installer.name, 'sha256': expected[installer.name],
                         'size': installer.stat().st_size, 'signature': 'unsigned'},
                 'zip': {'name': zip_path.name, 'sha256': sha(zip_path), 'size': zip_path.stat().st_size}}
    write_trial_guides(options.output, {'version': options.version, 'artifacts': artifacts}, options.trial_url)
    if source_provenance() != provenance:
        raise ValueError('Build inputs changed during packaging. Rebuild into a new output folder.')
    record = options.output / 'preview-artifact.json'
    temporary_record = record.with_suffix('.json.part')
    json_file(temporary_record, {'name': installer.name, 'sha256': expected[installer.name], 'artifacts': artifacts,
               'version': options.version, 'trial': '.trial.' in options.version, 'expiresUtc': options.ends_utc,
               'timeZone': options.time_zone, **provenance, 'installerInventorySha256': sha(manifest),
               'fileSha256': {name: expected[name] for name in members if name != installer.name},
               'builder': BUILDER, 'nsisSha256': NSIS_SHA,
               'trial2InstallerSha256': LEGACY_EXE_SHA if options.legacy else None,
               'trial3InventorySha256': PREVIOUS_INVENTORY_SHA if options.previous_inventory else None,
               'trial4InventorySha256': TRIAL4_INVENTORY_SHA if options.trial4_inventory else None,
               'trial6InventorySha256': TRIAL6_INVENTORY_SHA if options.trial6_inventory else None,
               'trial8InventorySha256': TRIAL8_INVENTORY_SHA if options.trial8_inventory else None,
               'trial9InventorySha256': TRIAL9_INVENTORY_SHA if options.trial9_inventory else None,
               'previewLicenseSha256': {lang: sha(core / f'PREVIEW_LICENSE.{lang}.txt') for lang in ('ja','en')}
               if options.license_en else None,
               'trial5InventorySha256': TRIAL5_INVENTORY_SHA if options.trial5_inventory else None,
               'electronArchiveSha256': ELECTRON_SHA, 'pythonArchiveSha256': PYTHON_SHA, 'wheelLockSha256': sha(options.wheel_lock)})
    temporary_record.replace(record)
    print(zip_path)


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ('output', 'assets', 'node', 'builder', 'electron', 'wheels', 'wheel-lock', 'ripgrep'):
        parser.add_argument('--' + key, required=True, type=lambda value: Path(value).resolve())
    for key in ('nsis', 'legacy', 'previous-inventory', 'trial4-inventory', 'trial5-inventory', 'trial6-inventory', 'trial8-inventory', 'trial9-inventory', 'license-en', 'license-ja'):
        parser.add_argument('--' + key, type=lambda value: Path(value).resolve())
    parser.add_argument('--trial-url')
    parser.add_argument('--version', required=True)
    parser.add_argument('--ends-utc')
    parser.add_argument('--time-zone')
    parser.add_argument('--stage-only', action='store_true')
    parser.add_argument('--dxil-redist', type=Path, help='SDK 10.0.26100.7705 Redist/D3D/x64/dxil.dll')
    args = parser.parse_args()
    if args.version == TRIAL13:
        if not args.dxil_redist:
            parser.error('trial.13 requires the SDK Redist DXIL input (--dxil-redist)')
        checked(args.dxil_redist, DXIL_REDIST_SHA)
        if args.trial_url:
            parser.error('trial.13 uses the official versioned Release URL')
    source_marker = ROOT / 'preview-source-release.json'
    source_code = (ROOT / 'kmad_core/project_runtime_paths.py').read_text(encoding='utf-8')
    args.public_source = '\nPUBLIC_PREVIEW_SOURCE = True\n' in source_code
    if args.public_source or source_marker.exists():
        if not args.public_source or not source_marker.is_file():
            parser.error('Public preview source requires its release profile and deadline.')
        source_release = loads(source_marker.read_text(encoding='utf-8'))
        if source_release != {'schemaVersion': 1, 'expiresUtc': '2027-06-30T15:00:00Z', 'timeZone': 'Asia/Tokyo'}:
            parser.error('Public preview release profile differs from the C release decision.')
        if args.ends_utc not in (None, source_release['expiresUtc']) or args.time_zone not in (None, source_release['timeZone']):
            parser.error('The self-build uses the public preview source deadline.')
        args.ends_utc, args.time_zone = source_release['expiresUtc'], source_release['timeZone']
        args.license_en = args.license_en or ROOT / 'PREVIEW_LICENSE.en.txt'
        args.license_ja = args.license_ja or ROOT / 'PREVIEW_LICENSE.ja.txt'
    if args.version == TRIAL13 and not (args.license_ja and args.license_en):
        parser.error('trial.13 requires the combined Community terms and Microsoft addendum in both languages')
    if not args.ends_utc or not args.time_zone:
        parser.error('--ends-utc and --time-zone are required for internal builds.')
    if args.trial9_inventory and (args.ends_utc, args.time_zone) != ('2027-06-30T15:00:00Z', 'Asia/Tokyo'):
        parser.error('Trial.9 updates in phase C use the common public preview deadline.')
    if bool(args.license_en)!=bool(args.license_ja) or (args.trial9_inventory and not args.license_en and not args.stage_only):
        parser.error('A phase C installer requires both approved license texts (--license-en and --license-ja).')
    license_inputs = {'en':args.license_en,'ja':args.license_ja} if args.license_en else {}
    for file in license_inputs.values():
        if not file.is_file() or not file.read_text(encoding='utf-8-sig').strip():
            parser.error('The approved license input must be a nonempty UTF-8 file.')
    if args.trial_url and not re.fullmatch(r'https://drive\.google\.com/(?:file/d/|drive/folders/)[A-Za-z0-9_-]+(?:/view)?', args.trial_url):
        parser.error('--trial-url must be the approved private Drive file or folder URL.')

    if not re.fullmatch(r'\d+\.\d+\.\d+-preview\.\d+(?:\.trial\.\d+)?', args.version):
        parser.error('Use a preview version, with an optional .trial.N suffix for an early build.')
    end = datetime.strptime(args.ends_utc, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    if end.strftime('%Y-%m-%dT%H:%M:%SZ') != args.ends_utc:
        parser.error('--ends-utc must be canonical UTC with second precision.')
    if not re.fullmatch(r'[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*', args.time_zone):
        parser.error('--time-zone must be an IANA zone identifier.')
    # Node includes ICU timezone data on Windows without installing an OS database.
    subprocess.run([str(args.node), '-e', 'new Intl.DateTimeFormat("en",{timeZone:process.argv[1]})', args.time_zone], check=True)
    if subprocess.check_output([str(args.node), '--version'], text=True).strip() != 'v24.24.0':
        parser.error('The preview build uses the B-I pinned Node 24.24.0.')
    builder_manifest = args.builder / 'node_modules/electron-builder/package.json'
    if loads(builder_manifest.read_text(encoding='utf-8'))['version'] != BUILDER:
        parser.error(f'The preview build uses electron-builder {BUILDER}.')
    checked(args.electron, ELECTRON_SHA)
    provenance = source_provenance()
    args.output.mkdir()
    packaged = args.output / 'app'
    packaged.mkdir()
    frontend = ROOT / 'electron-matrix-viewer'
    for name in ('assets', 'lib', 'renderer'):
        shutil.copytree(frontend / name, packaged / name)
    for source in (frontend / 'main.cjs', *sorted(frontend.glob('*preload.cjs'))):
        shutil.copyfile(source, packaged / source.name)
    json_file(packaged / 'package.json', {'name': 'kmad-core-preview', 'version': args.version, 'private': True,
                                          'description': 'K-MAD-Core Windows Preview', 'author': 'K-MAD-Core',
                                          'main': 'main.cjs'})
    core = args.output / 'core'
    stage_core(args, core)
    for language,file in license_inputs.items():
        # The installer presents the same terms that accompany the installed files.
        (core / f'PREVIEW_LICENSE.{language}.txt').write_text(file.read_text(encoding='utf-8-sig'), encoding='utf-8-sig')
    dist = args.output / 'electron'
    expand(args.electron, dist)
    if args.version == TRIAL13:
        shutil.copyfile(checked(args.dxil_redist, DXIL_REDIST_SHA), dist / 'dxil.dll')
    notes = core / 'notices'
    for filename in ('LICENSE', 'LICENSES.chromium.html'):
        shutil.copyfile(dist / filename, notes / ('Electron-' + filename))
    with (core / 'THIRD_PARTY_NOTICES.txt').open('a', encoding='utf-8') as notices:
        notices.write('\nElectron and Chromium notices / Electron・Chromiumの表示:\n'
                      'notices/Electron-LICENSE\nnotices/Electron-LICENSES.chromium.html\n')
    if args.version == TRIAL13:
        dxc_notice = checked(ROOT / 'tools/preview_guide/DXC-LICENSE.txt',
                             '27a49e35d1da96eba18fba54bc882667ff0ff8c0254f16f2b6e165d605ba7df8')
        shutil.copyfile(dxc_notice, notes / 'DXC-LICENSE.txt')
        release = f'https://github.com/altheahfy/K-MAD-Core-Release/releases/download/{TRIAL13}/'
        with (core / 'THIRD_PARTY_NOTICES.txt').open('a', encoding='utf-8') as notices:
            notices.write('\n対応ソース・第三者告知 / Corresponding sources and notices\n'
                          + release + 'FFmpeg-Electron-44.13.3-Windows-x64-source.zip\n'
                          + release + 'Third-party-notices-and-sources.zip\n'
                          + 'Dawn bundled DirectX Shader Compiler (dxcompiler.dll): notices/DXC-LICENSE.txt\n'
                          + 'Microsoft: PREVIEW_LICENSE.ja.txt / PREVIEW_LICENSE.en.txt\n')
    config = args.output / 'electron-builder.json'
    json_file(config, {'appId': 'com.kmad.core.preview', 'productName': 'K-MAD-Core-Preview',
                       'electronVersion': ELECTRON, 'electronDist': str(dist), 'asar': True,
                       'directories': {'output': str(args.output / 'out')}, 'npmRebuild': False,
                       'files': ['**/*'], 'extraResources': [{'from': str(core), 'to': 'core'}],
                       'win': {'target': [{'target': 'nsis', 'arch': ['x64']}], 'signExecutable': False,
                               'icon': str(packaged / 'assets/icon.ico'),
                               'artifactName': 'K-MAD-Core-Preview-${version}-win-x64.${ext}'},
                       'nsis': {'oneClick': False, 'perMachine': False, 'allowElevation': False,
                                'runAfterFinish': False, 'deleteAppDataOnUninstall': False, 'packElevateHelper': False}})
    if args.stage_only:
        return
    cli = builder_manifest.parent / 'out/cli/cli.js'
    subprocess.run([str(args.node), str(cli), '--config', str(config), '--win', '--x64', '--dir', '--publish', 'never'],
                   cwd=packaged, env={**os.environ, 'CSC_IDENTITY_AUTO_DISCOVERY': 'false'}, check=True)
    if args.version == TRIAL13:
        checked(args.output / 'out/win-unpacked/dxil.dll', DXIL_REDIST_SHA)
    installer, manifest = compile_wizard(args, args.output / 'out/win-unpacked', packaged / 'assets/icon.ico')
    write_bundle(args, installer, manifest, core, provenance)


if __name__ == '__main__':
    main()
