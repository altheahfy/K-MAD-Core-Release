"""Generate the two acquisition drafts and one offline trial entry page."""

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import file_digest, sha256
from html import escape
from json import dumps, loads
from pathlib import Path
import re
from stat import S_IFMT, S_IFREG
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile


PUBLIC_TRIAL = '0.1.0-preview.1.trial.13'
REPOSITORY = 'https://github.com/altheahfy/K-MAD-Core-Release'
SITE = {'ja': 'https://altheahfy.github.io/k-mad-jp-engineers/',
        'en': 'https://altheahfy.github.io/k-mad-en-engineers/'}

GUIDE = {
    'ja': {
        'title': 'Windows x64 初回プレビュー（未署名）',
        'before': 'ダウンロード前に確認',
        'check': 'Windows 11では、Windows セキュリティ → アプリとブラウザー コントロール → スマート アプリ コントロール（SAC）の設定を開き、現在の状態を確認してください。',
        'states': (
            ('オン', 'SACは未署名アプリの実行を止めることがあります。この初回プレビューは対象外です。ダウンロード前に中止してください。無効化するとほかのアプリに対する保護も下がるため、設定を変えずにお待ちください。対応方法は検討中です。'),
            ('評価モード', '後でオンになってCoreが起動できなくなると、期限内外を問わず、作業の再開やProjectの閲覧・取り出しもできなくなる場合があります。状態が変わっても保存済みのProjectは消えません。別の対象PCや対応版で開けるよう .kmad と対応する .kmad.data を一組で保管してください。この可能性を確認した上で、取得するか中止するかを選んでください。'),
            ('オフ、または非搭載を確認済み', '設定を変えずに通常の取得へ進んでください。Windows 10は非搭載です。'),
            ('状態不明', 'Windows 11で状態を確認できない場合は、ダウンロードを保留してください。'),
        ),
        'notice': '対応版が公開された場合に通知を受け取るには、公式GitHubリポジトリで Watch → Custom → Releases を選んでください。GitHubアカウントを使わない場合は公式サイトで公開情報をご確認ください。',
        'links': ('公式GitHubリポジトリ', '公式サイト'),
        'download': '限定共有の試験用ZIPを開く',
        'missing': '試験用ZIPのリンクは提供者が指定します。指定された取得元を確認するまでダウンロードは保留してください。',
        'steps': ('PCと保護設定を確認', 'ZIPを保存', 'ZIPを照合', 'すべて展開',
                  'EXEを照合', 'セットアップとSmartScreen', 'プレビューを起動', 'AIを接続'),
        'save': '正規の取得元と対象版を確認してZIPを保存し、ブラウザのダウンロード履歴から今回のファイルをフォルダーに表示してください。',
        'extract': 'MATCHに表示された同じZIPをエクスプローラーで選び、「すべて展開」で新しいフォルダーに展開してください。',
        'verify': '対象ファイルの「パスのコピー」を選びます。PowerShellに次の一行を貼ってEnterを押し、入力欄にファイルのパスを貼ってEnterを押してください。',
        'results': 'MATCHは一致です。表示された絶対パスの同じファイルを展開・実行してください。MISMATCH（不一致）、UNVERIFIED（確認不能）なら中止し、取得元・版・実ファイルを確認してください。再取得でファイル名が変わっても今回のファイルを指定し、再取得・差替えでは両方を確認してください。',
        'connect': '展開先のSTART_HERE.txtを開き、日英の接続ガイドを確認してください。初回はS→A→Rの順で、指定PC・役割・Projectの読取りを確認します。',
        'hashes': ('ZIPの照合は、取得した配布物全体の確認です。展開前に照合してください。',
                   'EXEの照合は、展開後に実行するファイルの確認です。起動前に照合してください。'),
        'warning': '実行時のSmartScreen',
        'examples': ('最初の画面に「Windows によって PC が保護されました」と表示される場合があります。',
                     '「詳細情報」を押すとアプリ名と発行元が表示され、環境によっては［実行］ボタンも表示されます。'),
        'choice': '正規取得元・対象版を確認し、未署名のEXEとZIPの両方が掲載されたSHA-256に一致していることが前提です。実行時に発行元不明のSmartScreen評判警告だけが表示され、Windowsが本人に選択を示した場合に限り、一度だけ続行または中止を選べます。再取得や候補の差替えがあれば二つとも照合し直してください。',
        'stop': '取得元や版が不明、照合できない・不一致、警告を判別できない、SAC・保存や実行のブロック、脅威検出、管理ポリシーで止まる場合は中止し、段階と表示を報告してください。Windowsの保護設定は変更しないでください。',
        'install': '導入先の確認と起動',
        'finish': '既定先または新しい専用フォルダを選びます。表示された最終パスを確認してインストールし、終了したらスタートメニューの K-MAD-Core-Preview を開きます。取り出し・閲覧に使うProjectは導入先の外で保管します。初回接続はHelpの案内を使用してください。',
    },
    'en': {
        'title': 'First preview for Windows x64 (unsigned)',
        'before': 'Check before downloading',
        'check': 'On Windows 11, open Windows Security → App & browser control → Smart App Control settings. Check the current state before downloading.',
        'states': (
            ('On', 'Smart App Control can block unsigned apps. This initial preview does not support PCs with Smart App Control on. Stop before downloading. Turning it off reduces protection for other apps as well, so we recommend leaving it on. We are evaluating compatibility options.'),
            ('Evaluation mode', 'If Smart App Control later turns on and prevents Core from opening, you may be unable to resume work, view projects or export them before or after the preview expires. A change to this setting does not erase saved projects. Keep the .kmad file and matching .kmad.data folder together so you can open them on another supported PC or a compatible release. Choose whether to download or stop.'),
            ('Off, or confirmed unavailable', 'Continue with the normal download and keep your settings unchanged. Windows 10 does not have Smart App Control.'),
            ('Unknown', 'If you cannot confirm the state on Windows 11, wait before downloading.'),
        ),
        'notice': 'To be notified if a compatible release is published, open the official GitHub repository and select Watch → Custom → Releases. If you do not use a GitHub account, check the official website for release updates.',
        'links': ('Official GitHub repository', 'Official website'),
        'download': 'Open the private trial ZIP',
        'missing': 'The trial organizer will provide the ZIP location. Wait until you can confirm that location before downloading.',
        'steps': ('Check your PC and protection settings', 'Download the ZIP', 'Verify the ZIP', 'Extract all files',
                  'Verify the EXE', 'Run setup and check SmartScreen', 'Open the preview', 'Connect your AI'),
        'save': 'Confirm the official source and intended version. Download the ZIP and show this specific download in its folder from your browser’s download history.',
        'extract': 'In File Explorer select the same ZIP shown by MATCH and use Extract All to extract it to a new folder.',
        'verify': 'Use Copy as path for the selected file. Paste the line below into PowerShell and press Enter. Paste the file path at the prompt and press Enter again.',
        'results': 'MATCH confirms the file. Extract or run the file at that exact path. Stop for MISMATCH or UNVERIFIED and check the source, version and file. If your browser renamed the download, select the newly downloaded file. Verify both files again after downloading or replacing them.',
        'connect': 'Open START_HERE.txt in the extracted folder for the connection guides. Connect S, A, then R and verify the intended PC, role and Project by reading the Project.',
        'hashes': ('Verify the downloaded ZIP before extraction. This checks the whole bundle.',
                   'Verify the extracted EXE before running the installer. This checks the file you are about to run.'),
        'warning': 'SmartScreen at launch',
        'examples': ('Windows may first show a message that it protected your PC.',
                     'More info shows the app name and publisher. Depending on your Windows settings, a Run button may also appear.'),
        'choice': 'Confirm the official source and the intended version, and match both the ZIP and its unsigned EXE against the published SHA-256 values. If the only message at launch is a SmartScreen reputation warning for an unknown publisher and Windows gives you a choice, you may decide once whether to continue or stop. If you download again or the candidate changes, repeat both checks.',
        'stop': 'Stop and report the step and message if the source or version is unknown, a hash cannot be verified or does not match, the warning is unclear, Smart App Control intervenes, saving or execution is blocked, a threat is detected, or an administrator policy stops you. Keep Windows protection settings unchanged.',
        'install': 'Choose the location and start Core',
        'finish': 'Choose the default location or enter a path for a new folder reserved for your Windows user. Confirm the final path and install. Then open K-MAD-Core-Preview from Start. Keep projects outside the installation folder. For the first connection, open the guide from Help.',
    },
}


def hash_command(extension, expected, prompt):
    """Read-only reproduction of the archived guide-r2 command."""
    if extension not in ('.zip', '.exe') or not re.fullmatch(r'[0-9a-fA-F]{64}', expected):
        raise ValueError('A ZIP or EXE and its fixed SHA-256 are required')
    return (
        f"""try {{ $path = (Read-Host '{prompt}').Trim('"'); """
        f"""if ($path -notmatch '^[A-Za-z]:[\\\\/]' -or [IO.Path]::GetExtension($path) -ine '{extension}') {{ throw 'Select the intended file' }}; """
        """$file = Get-Item -LiteralPath $path -ErrorAction Stop; if ($file -isnot [IO.FileInfo]) { throw 'Select a file' }; """
        """$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName -ErrorAction Stop).Hash; """
        """if ($hash -notmatch '^[0-9A-Fa-f]{64}$') { throw 'Hash unavailable' }; """
        f"""if ($hash -ieq '{expected}') {{ 'MATCH  ' + $file.FullName }} else {{ 'MISMATCH  ' + $file.FullName }} }} """
        """catch { 'UNVERIFIED (check the selected file and read access)' }"""
    )


ASSETS = Path(__file__).with_name('preview_guide')
VERSION = r'\d+\.\d+\.\d+-preview\.\d+(?:\.trial\.\d+)?'
DRIVE_URL = r'https://drive\.google\.com/(?:file/d/|drive/folders/)[A-Za-z0-9_-]+(?:/view)?'
SHA256 = r'[0-9a-fA-F]{64}'
BUNDLE_TEXT = ('START_HERE.txt', 'CONNECT_AI.md', 'CONNECT_AI.en.md')
ARTIFACT_KINDS = ('zip', 'exe')
FIELDS = {
    'ja': {
        'zip': 'ダウンロード履歴から表示した、今回のZIPを一件指定してください。',
        'exe': '今回展開したフォルダーから、実行するEXEを一件指定してください。',
        'choose': 'ファイルを選ぶ', 'cancel': '照合を取り消す',
        'drop': 'ここにファイルをドロップすることもできます。',
        'name': '正規ファイル名', 'step': 'STEP 3へ',
        'unavailable': '！ 確認不能。照合欄を利用できません。通常設定のEdgeまたはChromeで案内を開き、確認できなければ中止してください。',
        'idle': 'ファイルを指定してください。',
        'locked': '先に同じZIPを指定してください（STEP 3）。',
        'checking': '… 処理中。',
        'match': '✓ 一致。',
        'mismatch': '× 不一致。展開・実行を中止し、取得元と対象版を確認してください。',
        'unverified': '！ 確認不能。',
        'picked-nothing': 'ファイルの選択が取り消されました。続けるには、同じファイルを指定し直してください。',
        'wrong-count': 'ファイルを一件だけ指定してください。フォルダーは指定できません。',
        'wrong-type': 'この照合欄に対応する拡張子のファイルを指定してください。',
        'too-large': 'この候補で照合できるファイルサイズを超えています。',
        'read-error': 'ファイルを読み取れないか、計算を完了できませんでした。再指定しても確認できなければ中止してください。',
        'outside': '照合欄の外にファイルが置かれたため、両方の照合結果を消しました。STEP 3で同じZIPを再指定してください。',
        'continuity': '一度照合したファイルを置き換えたり、移動・再取得・再展開したりした場合や、対象が分からなくなった場合はSTEP 3から照合し直してください。',
        'wait-zip': '展開する前に、STEP 3で今回のZIPを照合してください。',
        'wait-exe': '実行する前に、STEP 3とSTEP 5の両方で現在のファイルを照合してください。',
        'next-zip': '照合した同じZIPを展開する（STEP 4）',
        'next-exe': '両方の一致を確認してセットアップへ（STEP 6）',
    },
    'en': {
        'zip': 'Choose the ZIP you just downloaded, using your browser’s download history to locate it.',
        'exe': 'Choose the EXE you intend to run from the folder you just extracted.',
        'choose': 'Choose file', 'cancel': 'Cancel verification',
        'drop': 'You can also drop the file here.',
        'name': 'Published file name', 'step': 'Go to Step 3',
        'unavailable': '！ Unable to verify. This page cannot check the files. Open the guide in Edge or Chrome with normal settings. Stop if you cannot verify the files.',
        'idle': 'Choose a file.',
        'locked': 'Select the same ZIP first (Step 3).',
        'checking': '… Checking.',
        'match': '✓ Match.',
        'mismatch': '× Mismatch. Stop before extracting or running the file. Check the download source and version.',
        'unverified': '！ Unable to verify.',
        'picked-nothing': 'File selection was cancelled. Choose the same file again to continue.',
        'wrong-count': 'Choose exactly one file. Folders are not accepted.',
        'wrong-type': 'Choose a file with the extension shown for this verification box.',
        'too-large': 'This file exceeds the maximum size for verifying this candidate.',
        'read-error': 'The browser could not read or check the file. Try choosing it again. Stop if you cannot verify it.',
        'outside': 'You dropped a file outside a verification box, so both results were cleared. Select the same ZIP again in Step 3.',
        'continuity': 'Repeat verification from Step 3 if you replace, move, download or extract the files again, or if you are unsure which file you checked.',
        'wait-zip': 'Verify this download in Step 3 before extracting it.',
        'wait-exe': 'Verify the current files in both Step 3 and Step 5 before running the installer.',
        'next-zip': 'Extract the same ZIP you verified (Step 4)',
        'next-exe': 'Continue to setup once both files match (Step 6)',
    },
}


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def candidate(record, artifact_dir=None):
    """Validate the version and names; old manifests get their size from verified bytes."""
    version = record['version']
    if not re.fullmatch(VERSION, version):
        raise ValueError('Invalid preview candidate version')
    normalized = {}
    for kind in ARTIFACT_KINDS:
        item = record['artifacts'][kind]
        name = f'K-MAD-Core-Preview-{version}-win-x64.{kind}'
        digest = item['sha256']
        size = item.get('size')
        if name != item['name'] or not re.fullmatch(SHA256, digest):
            raise ValueError(f'Invalid candidate name or SHA-256: {kind}')
        if kind == 'exe' and item.get('signature') != 'unsigned':
            raise ValueError('The preview installer must be recorded as unsigned')
        if artifact_dir is not None:
            path = artifact_dir / name
            actual = path.stat().st_size
            if (size is not None and size != actual) or checksum(path) != digest.lower():
                raise ValueError(f'Candidate readback differs from the manifest: {kind}')
            size = actual
        if type(size) is not int or not 0 < size < 2**53:
            raise ValueError(f'Invalid candidate size: {kind}')
        normalized[kind] = {**item, 'name': name, 'sha256': digest.lower(), 'size': size}
    return {'version': version, 'artifacts': normalized}


def verify_members(artifact_dir, fixed, members):
    zip_item, exe_item = (fixed['artifacts'][kind] for kind in ARTIFACT_KINDS)
    names = set(BUNDLE_TEXT)
    if fixed['version'] == PUBLIC_TRIAL:
        names.update(('PREVIEW_LICENSE.ja.txt', 'PREVIEW_LICENSE.en.txt'))
    if set(members) != names:
        raise ValueError('Unexpected manifest for the bundled guides')
    expected = {**members, exe_item['name']: exe_item['sha256']}
    with ZipFile(artifact_dir / zip_item['name']) as archive:
        files = archive.infolist()
        if (len(files) != len(expected) or set(archive.namelist()) != set(expected)
                or any(entry.is_dir() or S_IFMT(entry.external_attr >> 16) not in (0, S_IFREG)
                       for entry in files)):
            raise ValueError('The ZIP must contain exactly the expected regular files')
        if archive.getinfo(exe_item['name']).file_size != exe_item['size']:
            raise ValueError('The size of the EXE inside the ZIP is inconsistent')
        for name, digest in expected.items():
            with archive.open(name) as stream:
                if not re.fullmatch(SHA256, digest) or file_digest(stream, 'sha256').hexdigest() != digest.lower():
                    raise ValueError(f'ZIP readback differs from the manifest: {name}')


def text_link(url, text):
    return f'<a href="{escape(url, quote=True)}">{escape(text)}</a>'


def verification_field(language, kind, item):
    words = FIELDS[language]
    heading = f'{language}-verify-{kind}'
    ident = f'{language}-{kind}'
    states = ('idle', 'locked', 'checking', 'match', 'mismatch', 'unverified', 'unavailable',
              'picked-nothing', 'wrong-count', 'wrong-type', 'too-large', 'read-error', 'outside', 'step')
    attributes = ' '.join(f'data-{key}="{escape(words[key], quote=True)}"' for key in states)
    first_zip = (f'<p data-first-zip hidden>{text_link(f"#{language}-verify-zip", words["step"])}</p>'
                 if kind == 'exe' else '')
    next_step = 'extract' if kind == 'zip' else 'install'
    return (
        f'<p id="{ident}-instructions">{escape(words[kind])}</p>\n'
        f'<p>{escape(words["name"])} <code>{escape(item["name"])}</code></p>\n'
        f'<p>{item["size"]:,} bytes</p>\n'
        f'<details><summary>SHA-256</summary><code>{item["sha256"]}</code></details>\n'
        f'<div class="verify-box" role="group" aria-labelledby="{heading}-title" aria-describedby="{ident}-instructions" '
        f'data-verify="{kind}" data-digest="{item["sha256"]}" data-size="{item["size"]}" data-enabled="false" {attributes}>\n'
        f'<p>{escape(words["drop"])}</p>\n'
        f'<input type="file" accept=".{kind}" hidden>\n'
        f'<button type="button" data-choose disabled>{escape(words["choose"])}</button>\n'
        f'<button type="button" data-cancel disabled>{escape(words["cancel"])}</button>\n'
        f'<p data-status data-state="unavailable" role="status" aria-live="polite">{escape(words["unavailable"])}</p>\n'
        f'{first_zip}</div>\n'
        f'<p data-after="{kind}" hidden>{text_link(f"#{language}-{next_step}", words[f"next-{kind}"])}</p>\n'
        f'<p class="note">{escape(words["continuity"])}</p>'
    )


def csp(style=None, script=None):
    def asset_hash(body):
        return "'sha256-" + b64encode(sha256(body.encode('utf-8')).digest()).decode('ascii') + "'"

    directives = ["default-src 'none'", "connect-src 'none'", "form-action 'none'", "base-uri 'none'"]
    if style is not None:
        directives += ['style-src ' + asset_hash(style), 'img-src data:']
    if script is not None:
        directives.append('script-src ' + asset_hash(script))
    return '<meta http-equiv="Content-Security-Policy" content="' + '; '.join(directives) + '">'


def download_copy(language, url):
    descriptions = {
        'ja': '本人が指定した非公開Driveの試行フォルダーから、下の名前のZIPを保存してください。',
        'en': 'Save the ZIP listed below from the private Drive trial folder designated by the organizer.',
    }
    label = GUIDE[language]['download']
    return (f'<p>{escape(descriptions[language])}</p>' +
            (f'<p>{text_link(url, label)}</p>' if url else ''))


PERSONAL_PC = {
    'ja': 'このプレビューは、ご自身が管理する個人用Windows PC向けです。同居する別のWindows利用者による意図的な改変への耐性は保証範囲外です。',
    'en': 'This preview is for personal Windows PCs you manage. Protection against deliberate changes by another local Windows user is outside the preview’s guarantees.',
}

TRIAL_UPDATE = {
    'ja': (
        '作業を保存し、Coreと接続中のAIアプリを通常終了します。ほかのWindowsアカウントは作業を保存してサインアウトします。'
        'ZIPとEXEを照合してから、前回と同じフォルダーに更新してください。通常起動後、File → 開く… で同じProjectを選び、'
        '既存のAI接続で同じProjectを読み取れれば完了です。'
    ),
    'en': (
        'Save your work and quit Core and its connected AI apps. Save work and sign out of other Windows accounts. '
        'Verify the ZIP and installer, then update in the same installation folder. '
        'After starting Core, open the same project with File → Open and check that your existing AI connection can read it.'
    ),
}


def render_guide(fixed, trial_url, *, site_draft):
    version, artifacts = fixed['version'], fixed['artifacts']
    official = version == PUBLIC_TRIAL
    template = (ASSETS / 'guide.html').read_text(encoding='utf-8')
    style = (ASSETS / 'guide.css').read_text(encoding='utf-8').strip()
    script = ''.join((ASSETS / name).read_text(encoding='utf-8') for name in ('copy.js', 'verify.js')).strip()
    values = {
        'VERSION': version, 'ZIP_NAME': artifacts['zip']['name'], 'EXE_NAME': artifacts['exe']['name'],
        'ZIP_BYTES': f'{artifacts["zip"]["size"]:,}',
        'EDITION': f'Windows x64 · {version}' if official else '公開前の校閲案 / Release draft for review' if site_draft else '非公開の改善確認 / Private trial',
        'STYLE': style, 'SCRIPT': script, 'CSP': csp(style, script),
    }
    for lang, words in FIELDS.items():
        title = 'すでに試行版を使っている場合' if lang == 'ja' else 'Update an existing trial installation'
        values[f'UPDATE_{lang.upper()}'] = (
            '' if site_draft or official else f'<h3>{escape(title)}</h3><p>{escape(TRIAL_UPDATE[lang])}</p>'
        )
        values[f'USE_{lang.upper()}'] = escape(PERSONAL_PC[lang])
        if official:
            label = '公式ReleaseからZIPを取得' if lang == 'ja' else 'Download the ZIP from the official release'
            terms = '利用条件・Microsoft別紙' if lang == 'ja' else 'Terms and Microsoft addendum'
            base = f'{REPOSITORY}/releases/download/{version}'
            values[f'DOWNLOAD_{lang.upper()}'] = (f'<p>{text_link(base + "/" + artifacts["zip"]["name"], label)}</p>'
                f'<p>{text_link(base + "/PREVIEW_LICENSE." + lang + ".txt", terms)}</p>')
        else:
            values[f'DOWNLOAD_{lang.upper()}'] = download_copy(lang, trial_url)
        for kind, artifact in artifacts.items():
            values[f'FIELD_{lang.upper()}_{kind.upper()}'] = verification_field(lang, kind, artifact)
            values[f'WAIT_{lang.upper()}_{kind.upper()}'] = (
                f'<p data-before="{kind}">{escape(words[f"wait-{kind}"])}</p>'
            )
    return re.sub(r'@@([A-Z_0-9]+)@@', lambda token: values[token[1]], template)


def release_drafts(fixed, site_url, trial_url):
    markdown = [f'# K-MAD-Core Windows x64 · {fixed["version"]}\n',
                '公開前の校閲案 / Draft for review\n']
    web = [f'<h1>K-MAD-Core Windows x64 · {fixed["version"]}</h1>',
           '<p>公開前の校閲案 / Draft for review</p>']
    if fixed['version'] == PUBLIC_TRIAL:
        markdown.pop()
        web.pop()
    for lang, language, labels in (
        ('ja', '日本語', ('利用条件とSAC', 'ZIPを照合（展開前）', 'EXEを照合（実行前）', '両方の一致後にセットアップとSmartScreen')),
        ('en', 'English', ('Check requirements and SAC', 'Verify the ZIP before extraction',
                           'Verify the EXE before running it', 'Setup and SmartScreen after both files match')),
    ):
        copy = GUIDE[lang]
        markdown.extend((f'## {language}\n', copy['title'], PERSONAL_PC[lang], copy['check'],
                         *(f'- **{state}** — {message}' for state, message in copy['states']),
                         copy['notice'], f'[{copy["links"][0]}]({REPOSITORY}) · [{copy["links"][1]}]({SITE[lang]})'))
        web.extend((f'<section lang="{lang}"><h2>{language}</h2>', f'<p>{escape(copy["title"])}</p>',
                    f'<p>{escape(PERSONAL_PC[lang])}</p>',
                    f'<p>{escape(copy["check"])}</p><dl>',
                    *(f'<dt>{escape(state)}</dt><dd>{escape(message)}</dd>' for state, message in copy['states']),
                    '</dl>', f'<p>{escape(copy["notice"])}</p>',
                    f'<p>{text_link(REPOSITORY, copy["links"][0])} · {text_link(SITE[lang], copy["links"][1])}</p>'))
        if trial_url:
            markdown.append(f'[{copy["download"]}]({trial_url})')
            web.append(f'<p>{text_link(trial_url, copy["download"])}</p>')
        for section, label in zip(('sac', 'verify-zip', 'verify-exe', 'install'), labels, strict=True):
            base = f'{SITE[lang]}preview/{PUBLIC_TRIAL}/index.html' if fixed['version'] == PUBLIC_TRIAL else site_url
            url = f'{base}#{lang}-{section}'
            markdown.append(f'[{label}]({url})')
            web.append(f'<p>{text_link(url, label)}</p>')
        markdown.extend((copy['choice'], copy['stop'], ''))
        web.extend((f'<p>{escape(copy["choice"])}</p>', f'<p>{escape(copy["stop"])}</p>', '</section>'))
    rows = ['| File | Bytes | SHA-256 |', '| --- | ---: | --- |']
    web.append('<table><thead><tr><th>File</th><th>Bytes</th><th>SHA-256</th></tr></thead><tbody>')
    for item in fixed['artifacts'].values():
        rows.append(f'| {item["name"]} | {item["size"]} | `{item["sha256"]}` |')
        web.append(f'<tr><td>{escape(item["name"])}</td><td>{item["size"]}</td><td><code>{item["sha256"]}</code></td></tr>')
    web.append('</tbody></table>')
    return ('\n\n'.join(markdown + ['\n'.join(rows)]) + '\n',
            '<!doctype html><html lang="ja"><meta charset="utf-8">' + csp()
            + '<title>K-MAD-Core Releases</title><main>' + '\n'.join(web) + '</main></html>\n')


def write_trial_guides(folder: Path, artifact, trial_url=None, *, site_url=None, manifest_digest=None):
    fixed = candidate(artifact)
    if trial_url and fixed['version'] == PUBLIC_TRIAL:
        raise ValueError('Use the official release URL for this version')
    if trial_url and not re.fullmatch(DRIVE_URL, trial_url):
        raise ValueError('Use the private Drive file or folder URL authorized for the trial')
    if site_url:
        location = urlsplit(site_url)
        if (not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9_./-]+', site_url)
                or '..' in location.path.split('/') or fixed['version'] not in location.path.split('/')):
            raise ValueError('Use a version-specific, authorized HTTPS guide URL')
    md, html = release_drafts(fixed, site_url or 'SITE_PREVIEW.html', trial_url)
    pages = {
        'START_TRIAL.html': render_guide(fixed, trial_url, site_draft=False),
        'SITE_PREVIEW.html': render_guide(fixed, trial_url, site_draft=True),
        'RELEASES_PREVIEW.md': md, 'RELEASES_PREVIEW.html': html,
    }
    page_digests = {}
    for name, content in pages.items():
        expected = content.encode('utf-8')
        with (folder / name).open('xb') as stream:
            stream.write(expected)
        actual = (folder / name).read_bytes()
        if actual != expected:
            raise ValueError(f'Guide readback failed: {name}')
        page_digests[name] = sha256(actual).hexdigest()
    readback = {
        'candidate': fixed['version'], 'fixedArtifacts': fixed['artifacts'],
        'sourceManifestSha256': manifest_digest,
        'publishedGuideUrlConfigured': bool(site_url), 'privateDownloadUrlConfigured': bool(trial_url),
        'pageSha256': page_digests,
    }
    with (folder / 'guide-readback.json').open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(dumps(readback, ensure_ascii=False, indent=2) + '\n')


def main():
    parser = ArgumentParser(description='Generate guide drafts from an existing preview without rebuilding it.')
    for arg in ('manifest', 'artifacts', 'output'):
        parser.add_argument('--' + arg, required=True, type=lambda path: Path(path).resolve())
    parser.add_argument('--trial-url')
    parser.add_argument('--site-url')
    options = parser.parse_args()
    if options.output.exists() or options.output.is_relative_to(options.artifacts):
        parser.error('Choose a new output directory separate from the candidate binaries')
    try:
        raw = options.manifest.read_bytes()
        record = loads(raw)
        fixed = candidate(record, options.artifacts)
        verify_members(options.artifacts, fixed, record['fileSha256'])
        with TemporaryDirectory(prefix='preview-guide-', dir=options.output.parent) as temporary:
            staged = Path(temporary) / 'guide'
            staged.mkdir()
            write_trial_guides(staged, fixed, options.trial_url, site_url=options.site_url,
                               manifest_digest=sha256(raw).hexdigest())
            staged.rename(options.output)
    except (ValueError, OSError, TypeError, KeyError, BadZipFile) as error:
        parser.error(str(error))
    print(options.output)


if __name__ == '__main__':
    main()

