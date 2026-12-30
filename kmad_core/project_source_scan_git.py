"""Read-only Git metadata; no status, filters, textconv, hooks or network."""
from pathlib import Path
import os
import time
from . import draft_store as ds
from .project_source_scan_process import run
from .project_source_scan import compare_raw, identity, relative, checked


def require_unborn(meta, branch, call):
    """An unresolved HEAD is not proof of absence: malformed refs also disappear."""
    from .project_source_scan import read_handle
    call(['check-ref-format',branch])
    common=Path(meta['commonDir'])
    loose=common/relative(branch)
    # lexists also detects dangling links. Never treat an unreadable ref as absent.
    try: loose.lstat()
    except FileNotFoundError: pass
    else: raise ds.DraftError('SCAN_GIT_UNAVAILABLE')
    packed=common/'packed-refs'
    try: packed.lstat()
    except FileNotFoundError: pass
    else:
        with read_handle(packed,common) as stream:raw=stream.read(2*1024*1024+1)
        ds.need(len(raw)<=2*1024*1024,'SCAN_GIT_UNAVAILABLE')
        for line in raw.splitlines():
            if line.startswith(b'#'):continue
            fields=line.split(b' ')
            if line.startswith(b'^'):
                oid=line[1:];valid=len(oid) in (40,64) and all(c in b'0123456789abcdef' for c in oid)
            else:
                oid=fields[0] if fields else b''
                valid=len(fields)==2 and bool(fields[1]) and len(oid) in (40,64) and all(c in b'0123456789abcdef' for c in oid)
                ds.need(len(fields)!=2 or fields[1]!=branch.encode('utf-8'),'SCAN_GIT_UNAVAILABLE')
            ds.need(valid,'SCAN_GIT_UNAVAILABLE')
    ds.need(not call(['for-each-ref','--format=%(refname)',branch]).strip(),'SCAN_GIT_UNAVAILABLE')


def metadata(root, tools, deadline):
    """Resolve only Git pointer files, never configs/hooks or arbitrary discovery."""
    from .project_target_binding import root_identity
    from .project_source_scan import read_handle
    marker=next((p/'.git' for p in (root,*root.parents) if (p/'.git').exists()),None)
    if marker is None:return None
    def pointer(path):
        with read_handle(path,path.parent) as f: raw=f.read(4097)
        ds.need(len(raw)<=4096,'SCAN_GIT_UNAVAILABLE')
        return raw.decode('utf-8').strip()
    checked(marker,marker.parent)
    if marker.is_dir():gitdir=marker
    else:
        text=pointer(marker);ds.need(text.startswith('gitdir: '),'SCAN_GIT_UNAVAILABLE')
        gitdir=Path(os.path.abspath(marker.parent/text[8:]))
    gi=root_identity(gitdir)
    common=gitdir
    if (gitdir/'commondir').exists():common=Path(os.path.abspath(gitdir/pointer(gitdir/'commondir')))
    return dict(gitDir=str(gitdir),gitDirIdentity=gi,commonDir=str(common),commonDirIdentity=root_identity(common))


def context(scope, acquired, tools, deadline, cancelled=None):
    root=scope.root
    meta=metadata(root,tools,deadline)
    if getattr(scope,'explicit_binding',False):
        ds.need(meta==scope.binding_metadata,'TARGET_ROOT_STALE')
    if acquired['request']['mode']=='file':
        # File viewing observes these handle bytes and binding identities only;
        # it makes no Git HEAD/index claim and starts no target/OSS process.
        return dict(kind='file', rootIdentity=identity(root),
                    scopeFingerprint=acquired['scopeFingerprint'], gitMetadata=meta)
    if meta is None:return dict(kind='non-git',rootIdentity=identity(root),scopeFingerprint=acquired['scopeFingerprint'])
    exe,entry=tools.get('git')
    env=dict(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='NUL',GIT_OPTIONAL_LOCKS='0',GIT_TERMINAL_PROMPT='0')
    def call(argv, stdin=b'', output_limit=2*1024*1024):
        code,out,err=run(exe,['--literal-pathspecs','-c','core.fsmonitor=false','-c','core.untrackedCache=false',
                              '-c','core.hooksPath=NUL','-c','submodule.recurse=false',*argv],
                         root,min(deadline,time.monotonic()+2),cancelled,env,stdin,output_limit)
        ds.need(code==0,'SCAN_GIT_UNAVAILABLE')
        return out
    top=Path(os.fsdecode(call(['rev-parse','--show-toplevel']).rstrip(b'\r\n')))
    gitdir=Path(os.fsdecode(call(['rev-parse','--absolute-git-dir']).rstrip(b'\r\n')))
    ds.need(os.path.normcase(str(gitdir))==os.path.normcase(meta['gitDir']),'TARGET_ROOT_STALE')
    ds.need(root.is_relative_to(top),'SCAN_GIT_UNAVAILABLE')
    checked(top,top);checked(gitdir,gitdir)
    # symbolic-ref uses return 1 for a detached HEAD.
    code,branch,_=run(exe,['--literal-pathspecs','-c','core.fsmonitor=false','symbolic-ref','--quiet','HEAD'],
                      root,min(deadline,time.monotonic()+2),cancelled,env)
    ds.need(code in (0,1),'SCAN_GIT_UNAVAILABLE')
    head_code,head_bytes,_=run(exe,['--literal-pathspecs','rev-parse','--verify','HEAD^{commit}'],
                      root,min(deadline,time.monotonic()+2),cancelled,env)
    head=head_bytes.decode('ascii').strip() if head_code==0 else None
    if head is None:
        # Both a malformed ref and an absent ref can produce show-ref exit 1.
        ds.need(code==0 and branch.strip().startswith(b'refs/heads/'),'SCAN_GIT_UNAVAILABLE')
        ref_code,_,_=run(exe,['show-ref','--verify','--quiet',branch.decode('utf-8').strip()],
                       root,min(deadline,time.monotonic()+2),cancelled,env)
        ds.need(ref_code==1,'SCAN_GIT_UNAVAILABLE')
        require_unborn(meta,branch.decode('utf-8').strip(),call)
    # Git paths are relative to cwd (scope.root), including for nested Projects.
    pathspecs=[relative(x).as_posix() for x in acquired['request']['paths']]
    entries={}
    for row in call(['ls-files','--full-name','--stage','-z','--',*pathspecs]).split(b'\x00'):
        if not row:continue
        entry_meta,path=row.split(b'\t',1);mode,oid,stage=entry_meta.split()
        ds.need(stage==b'0','SCAN_GIT_UNAVAILABLE')
        entries[os.fsdecode(path)]=oid.decode('ascii')
    tree={}
    for row in (call(['ls-tree','--full-name','-rz','HEAD','--',*pathspecs]) if head else b'').split(b'\x00'):
        if row:
            entry_meta,path=row.split(b'\t',1);mode,kind,oid=entry_meta.split()
            if kind==b'blob':tree[os.fsdecode(path)]=oid.decode('ascii')
    # Already validated acquisition members need no repeated filesystem walk.
    accepted={(root/name).relative_to(top).as_posix() for name in acquired['files']}
    def included(name):
        ds.need(time.monotonic()<deadline,'SCAN_LIMIT')
        if name in accepted:return True
        p=top/name
        if not p.is_relative_to(root):return False
        request=acquired['request']
        if not any(p==root/relative(x) or p.is_relative_to(root/relative(x)) for x in request['paths']):return False
        if any(p==root/relative(x) or p.is_relative_to(root/relative(x)) for x in request['excludePrefixes']):return False
        if p.exists() and scope.excluded(p):return False
        if any(p==Path(x) or p.is_relative_to(Path(x)) for x in scope.paths):return False
        return True
    scoped_index={k:v for k,v in entries.items() if included(k)}
    staged=sum(entries.get(k)!=tree.get(k) for k in set(entries)|set(tree) if included(k))
    deleted=sum(not (top/k).exists() for k in scoped_index)
    # Batch all required blobs once, avoiding one process per source file.
    wanted={}
    for name,item in acquired['files'].items():
        repo_name=(root/name).relative_to(top).as_posix()
        if repo_name in entries:wanted[name]=entries[repo_name]
    blobs={}
    oids=sorted(set(wanted.values()))
    if oids:
        data=call(['cat-file','--batch'],('\n'.join(oids)+'\n').encode('ascii'),40*1024*1024)
        for oid in oids:
            header,data=data.split(b'\n',1);parts=header.split()
            ds.need(len(parts)==3 and parts[0].decode()==oid and parts[1]==b'blob','SCAN_GIT_UNAVAILABLE')
            size=int(parts[2]);ds.need(size<=2*1024*1024 and len(data)>=size+1,'SCAN_GIT_UNAVAILABLE')
            blobs[oid]=data[:size];data=data[size+1:]
        ds.need(not data,'SCAN_GIT_UNAVAILABLE')
    counts=dict(identical=0,eolOnly=0,rawDifferent=0,untracked=0,deleted=deleted,indexVsHead=staged)
    for name,item in acquired['files'].items():
        oid=wanted.get(name)
        if not oid:counts['untracked']+=1;continue
        key=compare_raw(blobs[oid],item['raw'])
        counts[dict(identical='identical',**{'eol-only':'eolOnly','raw-different':'rawDifferent'})[key]]+=1
    ds.need(metadata(root,tools,deadline)==meta,'TARGET_ROOT_STALE')
    return dict(kind='git' if head else 'git-unborn',repoRoot=str(top),repoIdentity=identity(top),worktree=str(root),
                rootIdentity=identity(root),gitDir=str(gitdir),gitIdentity=identity(gitdir),head=head,
                branch=branch.decode('utf-8').strip() if code==0 else None,detached=code==1,
                scopeFingerprint=acquired['scopeFingerprint'],rawDifference=counts,
                dirtyMeaning='scope raw bytes vs index; EOL-only separate; not git status',
                gitToolSha256=entry['sha256'],indexScope=scoped_index,gitMetadata=meta)
