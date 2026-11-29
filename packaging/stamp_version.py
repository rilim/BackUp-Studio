"""Rewrite the version resources of an already built launcher (Windows only).

Used when a code-only update reuses a previously verified BackUpStudio.exe:
the machine code stays byte-for-byte the same, only the RT_VERSION and
RT_MANIFEST resources are replaced so File Properties show APP_VERSION.
Run this BEFORE signing; changing resources invalidates any signature.
"""
from pathlib import Path
import argparse
import re
import struct
import sys

from versioning import APP_VERSION, version_numbers

RT_VERSION, RT_MANIFEST = 16, 24
STRINGS = (("FileDescription", "BackUp Studio – Portable Windows x64"),
           ("FileVersion", None), ("InternalName", "BackUpStudio"),
           ("OriginalFilename", "BackUpStudio.exe"), ("ProductName", "BackUp Studio"),
           ("ProductVersion", None))


def _pad(data: bytes) -> bytes:
    return data + b"\0" * (-len(data) % 4)


def _node(key: str, value: bytes = b"", value_length: int = 0, text: bool = False, children=()) -> bytes:
    body = _pad(b"\0" * 6 + (key + "\0").encode("utf-16-le")) + value
    for child in children:
        body = _pad(body) + child
    return struct.pack("<HHH", len(body), value_length, int(text)) + body[6:]


def _string(key: str, value: str) -> bytes:
    data = (value + "\0").encode("utf-16-le")
    return _node(key, data, len(data) // 2, text=True)


def version_resource(version: str = APP_VERSION) -> bytes:
    a, b, c, d = version_numbers(version)
    ms, ls = (a << 16) | b, (c << 16) | d
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls,
                        0x3F, 0, 0x00040004, 1, 0, 0, 0)  # VOS_NT_WINDOWS32, VFT_APP
    values = {"FileVersion": f"{a}.{b}.{c}.{d}", "ProductVersion": version}
    table = _node("040904B0", text=True,
                  children=[_string(key, value or values[key]) for key, value in STRINGS])
    strings = _node("StringFileInfo", text=True, children=[table])
    variables = _node("VarFileInfo", text=True,
                      children=[_node("Translation", struct.pack("<HH", 0x409, 1200), 4)])
    return _node("VS_VERSION_INFO", fixed, len(fixed), children=[strings, variables])


def _api():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    sigs = {
        "LoadLibraryExW": ([wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD], wintypes.HMODULE),
        "FreeLibrary": ([wintypes.HMODULE], wintypes.BOOL),
        "FindResourceExW": ([wintypes.HMODULE, wintypes.LPVOID, wintypes.LPVOID, wintypes.WORD], wintypes.HANDLE),
        "LoadResource": ([wintypes.HMODULE, wintypes.HANDLE], wintypes.HANDLE),
        "LockResource": ([wintypes.HANDLE], wintypes.LPVOID),
        "SizeofResource": ([wintypes.HMODULE, wintypes.HANDLE], wintypes.DWORD),
        "BeginUpdateResourceW": ([wintypes.LPCWSTR, wintypes.BOOL], wintypes.HANDLE),
        "UpdateResourceW": ([wintypes.HANDLE, wintypes.LPVOID, wintypes.LPVOID, wintypes.WORD,
                             wintypes.LPVOID, wintypes.DWORD], wintypes.BOOL),
        "EndUpdateResourceW": ([wintypes.HANDLE, wintypes.BOOL], wintypes.BOOL),
    }
    for name, (args, result) in sigs.items():
        getattr(k, name).argtypes, getattr(k, name).restype = args, result
    return ctypes, k


def _read(path: Path, kind: int):
    """Return {language: bytes} for every language of resource id 1 of this type."""
    ctypes, k = _api()
    from ctypes import wintypes
    module = k.LoadLibraryExW(str(path), None, 0x2 | 0x20)  # DATAFILE | IMAGE_RESOURCE
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        languages = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, wintypes.LPVOID,
                                           wintypes.LPVOID, wintypes.WORD, ctypes.c_ssize_t)
        callback = callback_type(lambda module, kind, name, language, param: languages.append(language) or True)
        enum = k.EnumResourceLanguagesW
        enum.argtypes = [wintypes.HMODULE, wintypes.LPVOID, wintypes.LPVOID, callback_type, ctypes.c_ssize_t]
        enum.restype = wintypes.BOOL
        enum(module, kind, 1, callback, 0)  # FALSE with no languages simply means "not present"
        found = {}
        for language in languages:
            handle = k.FindResourceExW(module, kind, 1, language)
            if not handle:
                raise ctypes.WinError(ctypes.get_last_error())
            size = k.SizeofResource(module, handle)
            found[language] = ctypes.string_at(k.LockResource(k.LoadResource(module, handle)), size)
        return found
    finally:
        k.FreeLibrary(module)


def stamp(path: Path, version: str = APP_VERSION):
    if sys.platform != "win32":
        raise RuntimeError("stamp_version.py needs the Windows resource API")
    path = Path(path).resolve()
    versions, manifests = _read(path, RT_VERSION), _read(path, RT_MANIFEST)
    if not versions or not manifests:
        raise RuntimeError(f"No version or manifest resource in {path}")
    numbers = ".".join(map(str, version_numbers(version)))
    ctypes, k = _api()
    handle = k.BeginUpdateResourceW(str(path), False)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    ok = False
    try:
        data = version_resource(version)
        for language in versions:
            buffer = ctypes.create_string_buffer(data, len(data))
            if not k.UpdateResourceW(handle, RT_VERSION, 1, language, buffer, len(data)):
                raise ctypes.WinError(ctypes.get_last_error())
        for language, old in manifests.items():
            text = old.decode("utf-8")
            new, count = re.subn(r'(<assemblyIdentity\s+version=")[0-9.]+(")', rf"\g<1>{numbers}\g<2>", text, count=1)
            if count != 1:
                raise RuntimeError("Manifest assemblyIdentity version not found")
            raw = new.encode("utf-8")
            buffer = ctypes.create_string_buffer(raw, len(raw))
            if not k.UpdateResourceW(handle, RT_MANIFEST, 1, language, buffer, len(raw)):
                raise ctypes.WinError(ctypes.get_last_error())
        ok = True
    finally:
        if not k.EndUpdateResourceW(handle, not ok) and ok:
            raise ctypes.WinError(ctypes.get_last_error())
    print(f"Stamped {path.name} with version {version}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    stamp(parser.parse_args().executable)
