"""Read the filesystem change timestamp (os.stat reports creation time on Windows 3.12)."""
import ctypes
from ctypes import wintypes
import msvcrt


class _FileBasicInfo(ctypes.Structure):
    _fields_ = [('creation', ctypes.c_int64), ('access', ctypes.c_int64),
                ('write', ctypes.c_int64), ('change', ctypes.c_int64),
                ('attributes', wintypes.DWORD)]


_get_info = ctypes.WinDLL('kernel32', use_last_error=True).GetFileInformationByHandleEx
_get_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_get_info.restype = wintypes.BOOL


def change_time(path):
    """Return native ticks, or None to require a content hash on this filesystem."""
    info = _FileBasicInfo()
    with path.open('rb') as source:
        handle = msvcrt.get_osfhandle(source.fileno())
        if _get_info(handle, 0, ctypes.byref(info), ctypes.sizeof(info)) and info.change:
            return info.change
    return None
