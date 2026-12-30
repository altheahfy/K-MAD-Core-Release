"""Native-only Unicode clipboard; secrets never traverse host stdout/renderer."""
import ctypes
from ctypes import wintypes
from . import draft_store as ds


def copy_text(text):
    user = ctypes.WinDLL('user32',use_last_error=True)
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GlobalAlloc.argtypes=[wintypes.UINT,ctypes.c_size_t];kernel.GlobalAlloc.restype=wintypes.HGLOBAL
    kernel.GlobalLock.argtypes=[wintypes.HGLOBAL];kernel.GlobalLock.restype=ctypes.c_void_p
    kernel.GlobalUnlock.argtypes=[wintypes.HGLOBAL]
    kernel.GlobalFree.argtypes=[wintypes.HGLOBAL]
    user.SetClipboardData.argtypes=[wintypes.UINT,wintypes.HANDLE];user.SetClipboardData.restype=wintypes.HANDLE
    raw=(text+'\0').encode('utf-16-le'); handle=kernel.GlobalAlloc(0x42,len(raw))
    ds.need(bool(handle),'CLIPBOARD_UNAVAILABLE')
    transferred=False
    try:
        address=kernel.GlobalLock(handle);ds.need(bool(address),'CLIPBOARD_UNAVAILABLE')
        ctypes.memmove(address,raw,len(raw));kernel.GlobalUnlock(handle)
        ds.need(bool(user.OpenClipboard(None)),'CLIPBOARD_UNAVAILABLE')
        try:
            ds.need(bool(user.EmptyClipboard()),'CLIPBOARD_UNAVAILABLE')
            ds.need(bool(user.SetClipboardData(13,handle)),'CLIPBOARD_UNAVAILABLE');transferred=True
        finally:user.CloseClipboard()
    finally:
        if not transferred:kernel.GlobalFree(handle)
