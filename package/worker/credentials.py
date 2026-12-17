"""Read a single Generic Credential from the current Windows user's vault."""
import ctypes
from ctypes import wintypes
from ..core.profiles import target_name


class CredentialUnavailable(Exception):
    pass


class _Credential(ctypes.Structure):
    # CREDENTIALW from wincred.h. The blob is byte-counted, not NUL-terminated.
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.c_void_p), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def credential_message(profile):
    return ("SQL sign-in unavailable. Add or update the generic credential "
            f"'{target_name(profile)}' in Windows Credential Manager.")


def read_login(profile):
    api = ctypes.WinDLL("advapi32.dll")
    entry = ctypes.POINTER(_Credential)()
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(type(entry))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    cred_type_generic = 1
    if not api.CredReadW(target_name(profile), cred_type_generic, 0, ctypes.byref(entry)):
        raise CredentialUnavailable
    try:
        record = entry.contents
        if not record.UserName or not record.CredentialBlob or not record.CredentialBlobSize:
            raise CredentialUnavailable
        blob = ctypes.string_at(record.CredentialBlob, record.CredentialBlobSize)
        password = blob.decode("utf-16-le")
        if "\x00" in password:
            raise CredentialUnavailable
        return record.UserName, password
    except UnicodeError:
        raise CredentialUnavailable from None
    finally:
        api.CredFree(entry)
