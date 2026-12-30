"""Windows access checks used by the private preview installer."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
from hashlib import sha256
import msvcrt
import os
from pathlib import Path

from .project_runtime_paths import final_handle, normalized


ADD_FILE = 0x0002
ADD_DIRECTORY = 0x0004
DELETE_CHILD = 0x0040
DELETE = 0x00010000
READ_CONTROL = 0x00020000
WRITE_DAC = 0x00040000
WRITE_OWNER = 0x00080000
READ_DATA = 0x0001
WRITE_ATTRIBUTES = 0x0100
WRITE_EA = 0x0010
READ_SHARE = 1
WRITE_SHARE = 2
DELETE_SHARE = 4
ALL_SHARE = READ_SHARE | WRITE_SHARE | DELETE_SHARE
REPARSE = 0x0400
SYSTEM = 'S-1-5-18'
ADMINISTRATORS = 'S-1-5-32-544'
OWNER_RIGHTS = 'S-1-3-4'
TRUSTED_INSTALLER = 'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464'


def api(library, name, result, *arguments):
    function = getattr(library, name)
    function.argtypes = arguments
    function.restype = result
    return function


kernel = ctypes.WinDLL('kernel32', use_last_error=True)
security = ctypes.WinDLL('advapi32', use_last_error=True)
pointer = ctypes.c_void_p
out_pointer = ctypes.POINTER(pointer)
open_file = api(kernel, 'CreateFileW', w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, pointer, w.DWORD, w.DWORD, w.HANDLE)
close_handle = api(kernel, 'CloseHandle', w.BOOL, w.HANDLE)
free_local = api(kernel, 'LocalFree', pointer, pointer)


class FileInfo(ctypes.Structure):
    _fields_ = [('attributes', w.DWORD), ('created', w.FILETIME), ('accessed', w.FILETIME),
                ('written', w.FILETIME), ('volume', w.DWORD), ('size_high', w.DWORD),
                ('size_low', w.DWORD), ('links', w.DWORD), ('index_high', w.DWORD), ('index_low', w.DWORD)]


class SecurityAttributes(ctypes.Structure):
    _fields_ = [('length', w.DWORD), ('descriptor', pointer), ('inherit', w.BOOL)]


class AceHeader(ctypes.Structure):
    _fields_ = [('kind', w.BYTE), ('flags', w.BYTE), ('size', w.WORD)]


def winerror(path, code=None):
    error = ctypes.WinError(ctypes.get_last_error() if code is None else code)
    error.filename = str(path)
    return error


def file_info(handle, path):
    info = FileInfo()
    read_info = api(kernel, 'GetFileInformationByHandle', w.BOOL, w.HANDLE, ctypes.POINTER(FileInfo))
    if not read_info(handle, ctypes.byref(info)):
        raise winerror(path)
    if info.attributes & REPARSE or normalized(final_handle(handle)) != normalized(path):
        raise winerror(path, 123)
    return info


@contextmanager
def open_path(path, access=0, share=ALL_SHARE):
    # Open the object itself. Do not follow a reparse point at the last component.
    handle = open_file(str(path), access, share, None, 3, 0x02200000, None)
    if handle in (None, pointer(-1).value):
        raise winerror(path)
    try:
        yield handle, file_info(handle, path)
    finally:
        close_handle(handle)


def sid_text(sid):
    valid_sid = api(security, 'IsValidSid', w.BOOL, pointer)
    convert = api(security, 'ConvertSidToStringSidW', w.BOOL, pointer, out_pointer)
    value = pointer()
    if not sid or not valid_sid(sid) or not convert(sid, ctypes.byref(value)):
        raise ctypes.WinError(1337)
    try:
        return ctypes.wstring_at(value)
    finally:
        free_local(value)


def token_user():
    token = w.HANDLE()
    current = api(kernel, 'GetCurrentProcess', w.HANDLE)
    open_token = api(security, 'OpenProcessToken', w.BOOL, w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
    read_token = api(security, 'GetTokenInformation', w.BOOL, w.HANDLE, w.DWORD, pointer, w.DWORD, ctypes.POINTER(w.DWORD))
    if not open_token(current(), 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = w.DWORD()
        read_token(token, 1, None, 0, ctypes.byref(size))
        record = ctypes.create_string_buffer(size.value)
        if not read_token(token, 1, record, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return sid_text(pointer.from_buffer(record).value)
    finally:
        close_handle(token)


def access_list(handle, path):
    owner, acl, descriptor = pointer(), pointer(), pointer()
    info = api(security, 'GetSecurityInfo', w.DWORD, w.HANDLE, w.DWORD, w.DWORD,
               out_pointer, out_pointer, out_pointer, out_pointer, out_pointer)
    result = info(handle, 1, 5, ctypes.byref(owner), None, ctypes.byref(acl), None, ctypes.byref(descriptor))
    if result:
        raise winerror(path, result)
    try:
        if not acl.value:
            return sid_text(owner.value), None, False
        control, revision = w.WORD(), w.DWORD()
        read_control = api(security, 'GetSecurityDescriptorControl', w.BOOL, pointer, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD))
        if not read_control(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise winerror(path)
        get_ace = api(security, 'GetAce', w.BOOL, pointer, w.DWORD, out_pointer)
        entries = []
        # The ACL header contains the count of fixed-header ACE records.
        for index in range(w.WORD.from_address(acl.value + 4).value):
            ace = pointer()
            if not get_ace(acl, index, ctypes.byref(ace)):
                raise winerror(path)
            header = AceHeader.from_address(ace.value)
            if header.kind not in (0, 1) or header.size < 16:
                raise winerror(path, 1336)
            mask = w.DWORD.from_address(ace.value + 4).value
            entries.append((header.kind, header.flags, mask, sid_text(ace.value + 8)))
        return sid_text(owner.value), entries, bool(control.value & 0x1000)
    finally:
        free_local(descriptor)


def mapped_mask(mask):
    # Map directory/file generic access rights before looking for effective grants.
    if mask & 0x10000000:
        mask |= 0x001F01FF
    if mask & 0x40000000:
        mask |= 0x00120116
    return mask


def safe_access(owner, entries, trusted, *, ancestor=False, drive_root=False):
    if entries is None:
        return False
    applicable = [(kind, mask, sid) for kind, flags, mask, sid in entries if not flags & 0x08]
    if owner not in trusted and not any(sid == OWNER_RIGHTS for _, _, sid in applicable):
        return False  # Without an applicable Owner Rights ACE the owner can change the DACL.
    forbidden = DELETE_CHILD | WRITE_DAC | WRITE_OWNER
    if not drive_root:
        forbidden |= DELETE | WRITE_ATTRIBUTES | WRITE_EA
    if not ancestor:
        forbidden |= ADD_FILE | ADD_DIRECTORY
    # Deny ACEs cannot create rights. Inherit-only grants are checked on the actual child.
    return not any(kind == 0 and (owner if sid == OWNER_RIGHTS else sid) not in trusted
                   and mapped_mask(mask) & forbidden for kind, mask, sid in applicable)


def trusted_principals(user, path, *, ancestor=False):
    principals = {user, SYSTEM, ADMINISTRATORS}
    if ancestor:
        windows = ctypes.create_unicode_buffer(32768)
        get_windows = api(kernel, 'GetWindowsDirectoryW', w.UINT, w.LPWSTR, w.UINT)
        size = get_windows(windows, len(windows))
        if 0 < size < len(windows) and path.drive.casefold() == Path(windows.value).drive.casefold():
            principals.add(TRUSTED_INSTALLER)
    return principals


def private_dacl(user, *, inherit):
    trustees = dict.fromkeys((user, SYSTEM, ADMINISTRATORS))
    flags = 'OICI' if inherit else ''
    return 'D:P' + ''.join(f'(A;{flags};FA;;;{sid})' for sid in trustees)


@contextmanager
def security_descriptor(dacl, path):
    descriptor = pointer()
    convert = api(security, 'ConvertStringSecurityDescriptorToSecurityDescriptorW', w.BOOL,
                  w.LPCWSTR, w.DWORD, out_pointer, pointer)
    if not convert(dacl, 1, ctypes.byref(descriptor), None):
        raise winerror(path)
    try:
        yield descriptor
    finally:
        free_local(descriptor)


def dacl_snapshot(handle, path):
    descriptor = pointer()
    info = api(security, 'GetSecurityInfo', w.DWORD, w.HANDLE, w.DWORD, w.DWORD,
               out_pointer, out_pointer, out_pointer, out_pointer, out_pointer)
    code = info(handle, 1, 4, None, None, None, None, ctypes.byref(descriptor))
    if code:
        raise winerror(path, code)
    convert = api(security, 'ConvertSecurityDescriptorToStringSecurityDescriptorW', w.BOOL,
                  pointer, w.DWORD, w.DWORD, out_pointer, pointer)
    text = pointer()
    try:
        if not convert(descriptor, 1, 4, ctypes.byref(text), None):
            raise winerror(path)
        return ctypes.wstring_at(text)
    finally:
        if text.value:
            free_local(text)
        free_local(descriptor)


def set_dacl(handle, path, dacl):
    if not isinstance(dacl, str) or not dacl.startswith('D:'):
        raise ValueError('Invalid installer DACL')
    with security_descriptor(dacl, path) as descriptor:
        present, defaulted = w.BOOL(), w.BOOL()
        acl = pointer()
        read = api(security, 'GetSecurityDescriptorDacl', w.BOOL, pointer, ctypes.POINTER(w.BOOL),
                   out_pointer, ctypes.POINTER(w.BOOL))
        control, revision = w.WORD(), w.DWORD()
        flags = api(security, 'GetSecurityDescriptorControl', w.BOOL, pointer,
                    ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD))
        if not read(descriptor, ctypes.byref(present), ctypes.byref(acl), ctypes.byref(defaulted)):
            raise winerror(path)
        if not present.value or not acl.value:
            raise ValueError('The installer does not write a null DACL')
        if not flags(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise winerror(path)
        inheritance = 0x80000000 if control.value & 0x1000 else 0x20000000
        set_info = api(security, 'SetSecurityInfo', w.DWORD, w.HANDLE, w.DWORD, w.DWORD,
                       pointer, pointer, pointer, pointer)
        code = set_info(handle, 1, inheritance | 4, None, None, acl, None)
        if code:
            raise winerror(path, code)


def make_directory(path, user):
    create = api(kernel, 'CreateDirectoryW', w.BOOL, w.LPCWSTR, ctypes.POINTER(SecurityAttributes))
    with security_descriptor(private_dacl(user, inherit=True), path) as descriptor:
        attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor.value, False)
        if not create(str(path), ctypes.byref(attributes)):
            raise winerror(path)


def make_file(path, user):
    """Open a new staging file with a protected DACL before exposing its contents."""
    with security_descriptor(private_dacl(user, inherit=False), path) as descriptor:
        attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor.value, False)
        handle = open_file(str(path), 0x40000000 | READ_CONTROL, READ_SHARE, ctypes.byref(attributes), 1, 0x80, None)
        if handle in (None, pointer(-1).value):
            raise winerror(path)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
    except OSError:
        close_handle(handle)
        raise
    try:
        return os.fdopen(fd, 'wb')
    except BaseException:
        os.close(fd)
        raise


def handle_hash(handle, path):
    read = api(kernel, 'ReadFile', w.BOOL, w.HANDLE, pointer, w.DWORD, ctypes.POINTER(w.DWORD), pointer)
    buffer = ctypes.create_string_buffer(1024 * 1024)
    count = w.DWORD()
    checksum = sha256()
    while read(handle, buffer, len(buffer), ctypes.byref(count), None):
        if not count.value:
            return checksum.hexdigest()
        checksum.update(memoryview(buffer)[:count.value])
    raise winerror(path)


def mark_for_deletion(handle, path):
    # FileDispositionInfo uses a single BOOLEAN. Windows verifies that directories are empty.
    delete = w.BYTE(1)
    update = api(kernel, 'SetFileInformationByHandle', w.BOOL, w.HANDLE, ctypes.c_int, pointer, w.DWORD)
    if not update(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
        raise winerror(path)
