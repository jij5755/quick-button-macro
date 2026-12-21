"""JYOR에서 고친 버튼 받기(2026-12-19, Qt 없음).

JYOR 인식 화면이 프리셋 파일의 버튼(이름·둘째 줄·입력 글자·품목번호)을 직접 고친다. 매크로는 저장할 때 파일을
통째로 쓰므로, 저장 직전과 1.5초마다 '파일이 내가 마지막에 본 것과 다른가'를 보고 JYOR이 바꾼 칸만 받아들인다.
잠금·표시 이름은 JYOR `pipefitter/quick_edit.py`와 똑같아야 한다.
"""
import contextlib
import ctypes
import os
from ctypes import wintypes

SYNC_MARK = "QuickButtonMacro_JYOR_Sync_v1"          # 이 이름이 있으면 JYOR이 편집을 허용한다
SEARCH_MARK = "QuickButtonMacro_JYOR_Sync_v2"        # JYOR 검색 설정(EXTRA)도 보존할 줄 안다(2026-12-21)
FILE_LOCK = "QuickButtonMacro_PresetFile_Lock"
EXTRA = ("jyor_search", "jyor_tap")                  # JYOR만 쓰는 칸 — 매크로는 보존만, 값이 있을 때만 적는다
FIELDS = ("label", "label2", "text", "erp_code") + EXTRA
POLL_MS = 1500

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def announce():
    """'편집을 받을 줄 안다'는 표시. 돌려준 핸들은 프로세스가 끝날 때 저절로 닫힌다."""
    return [_k32.CreateMutexW(None, False, n) for n in (SYNC_MARK, SEARCH_MARK)]


@contextlib.contextmanager
def file_lock(timeout_ms=3000):
    """프리셋 파일 잠금. 같은 스레드가 겹쳐 잡아도 된다. 못 잡아도 사용자 편집을 잃지 않게 저장은 진행한다."""
    h = _k32.CreateMutexW(None, False, FILE_LOCK)
    got = bool(h) and _k32.WaitForSingleObject(h, timeout_ms) in (0, 0x80)      # 0x80 = 앞 주인이 죽으며 남긴 것
    try:
        yield got
    finally:
        if got:
            _k32.ReleaseMutex(h)
        if h:
            _k32.CloseHandle(h)


def signature(path):
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def values(button):
    return {f: str(button.get(f) or "") for f in FIELDS}


def extras(button):
    """버튼 데이터에서 JYOR 검색 설정만(빈 칸은 뺌)."""
    return {f: str(button[f]) for f in EXTRA if button.get(f)}


def put(button, diff):
    """받은 칸을 버튼 데이터에 넣음. 비운 검색 설정은 칸째 지운다."""
    for f, v in diff.items():
        if f in EXTRA and not v:
            button.pop(f, None)
        else:
            button[f] = v


def snapshot(data):
    """비교용 기준본: [(세트 이름, [(네 값, 자리)])]"""
    sets = data.get("sets") if isinstance(data, dict) else None
    return [(s.get("name"), [(values(b), (b.get("x"), b.get("y"))) for b in s.get("buttons") or []])
            for s in sets or [] if isinstance(s, dict)]


def changes(base, now):
    """기준본 → 파일에서 달라진 버튼 [(세트 번호, 버튼 번호, {칸: 새 값})]. 세트·버튼 구성이 다르면 None."""
    if [(n, len(b)) for n, b in base] != [(n, len(b)) for n, b in now]:
        return None
    out = []
    for si, ((_n, old), (_m, new)) in enumerate(zip(base, now)):
        for bi, ((ov, _p), (nv, _q)) in enumerate(zip(old, new)):
            diff = {f: nv[f] for f in FIELDS if nv[f] != ov[f]}
            if diff:
                out.append((si, bi, diff))
    return out


def locate(mem, index, old, pos, count):
    """메모리의 버튼들 mem([(값, 자리)])에서 기준본의 index번째 버튼이 지금 몇 번째인지. 모르면 None.

    JYOR이 쓴 뒤 매크로에서 버튼을 지우거나 옮겼을 수 있어 번호만 믿지 않는다."""
    same = [i for i, (v, _p) in enumerate(mem) if v == old]
    exact = [i for i in same if mem[i][1] == pos]
    if exact:
        return index if index in exact else exact[0]
    if len(mem) == count and index < count and (mem[index][1] == pos or index in same):
        return index                       # 매크로에서 값만 고쳤거나 자리만 옮김
    return same[0] if len(same) == 1 else None
