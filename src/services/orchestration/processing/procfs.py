"""Bảng tiến trình Linux đọc từ `/proc`, dùng chung cho telemetry, giữ chỗ và dọn scratch.

Định danh tiến trình bằng cặp (PID, thời điểm khởi động) như `psutil` làm, vì PID được
tái sử dụng. Không thêm dependency: lock runtime không có `psutil`.
"""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

PROC_ROOT = Path("/proc")


@dataclass(frozen=True)
class ProcessEntry:
    """Một dòng `/proc/<pid>/stat`: cha, process group và thời điểm khởi động (clock tick)."""

    pid: int
    parent: int
    group: int
    started: int


def process_table(proc_root: Path = PROC_ROOT) -> dict[int, ProcessEntry] | None:
    """Mọi tiến trình đọc được; None khi không có `/proc` (không phải Linux hoặc bị chặn)."""
    if os.name == "nt" and not proc_root.is_dir():
        return _windows_process_table()
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return None
    table: dict[int, ProcessEntry] = {}
    for entry in entries:
        if not entry.name.isdecimal():
            continue
        try:
            # comm có thể chứa dấu cách/ngoặc: chỉ tách phần sau dấu ')' cuối cùng.
            # Sau đó: state, ppid, pgrp, ... và starttime là field thứ 22 của cả dòng (index 19).
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            pid = int(entry.name)
            started = int(fields[19]) if len(fields) > 19 else 0
            table[pid] = ProcessEntry(pid=pid, parent=int(fields[1]), group=int(fields[2]), started=started)
        except (OSError, ValueError, IndexError):
            continue  # Tiến trình thoát giữa lúc liệt kê và lúc đọc.
    return table


def process_tree(table: dict[int, ProcessEntry], roots: set[int]) -> set[int]:
    """`roots` còn sống cùng toàn bộ con cháu theo PPID, kể cả con tự mở session/process group riêng."""
    children: dict[int, list[int]] = {}
    for entry in table.values():
        children.setdefault(entry.parent, []).append(entry.pid)
    found: set[int] = set()
    pending = [pid for pid in roots if pid in table]
    while pending:
        pid = pending.pop()
        if pid in found:
            continue
        found.add(pid)
        pending.extend(children.get(pid, ()))
    return found


def resident_gb(pid: int, proc_root: Path = PROC_ROOT) -> float | None:
    """RSS của một PID (GiB); None khi tiến trình đã thoát hoặc là kernel thread."""
    if os.name == "nt" and not proc_root.is_dir():
        return _windows_resident_gb(pid)
    try:
        for line in (proc_root / str(pid) / "status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                value = int(line.split()[1]) / 1024**2
                return value if value >= 0 else None
    except (OSError, ValueError, IndexError):
        return None
    return None


def process_alive(pid: int, proc_root: Path = PROC_ROOT) -> bool:
    """Tiến trình cùng máy còn tồn tại hay không (dùng để bỏ giữ chỗ của worker đã chết)."""
    if os.name == "nt" and not proc_root.is_dir():
        return _windows_process_alive(pid)
    return (proc_root / str(pid)).is_dir()


def _windows_process_alive(pid: int) -> bool:
    """Windows không có `/proc`: hỏi kernel. Không chắc thì coi là còn sống; giữ chỗ vẫn hết hạn theo heartbeat.

    Không dùng `os.kill(pid, 0)`: trên Windows lệnh đó gọi TerminateProcess.
    """
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p  # HANDLE 64-bit, không để ctypes cắt về int
    kernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: tiến trình có, thuộc user khác.
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


_SNAPPROCESS, _QUERY_LIMITED = 0x2, 0x1000  # TH32CS_SNAPPROCESS, PROCESS_QUERY_LIMITED_INFORMATION
_CONSOLE_HOSTS = {"conhost.exe", "openconsole.exe"}


def _kernel32():  # noqa: ANN202 - ctypes.WinDLL chỉ có trên Windows
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    # HANDLE 64 bit: không khai báo thì ctypes truyền int 32 bit.
    kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    kernel32.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(ctypes.c_ulonglong)] * 4)
    return kernel32


def _windows_started(kernel32, pid: int) -> int:  # noqa: ANN001
    """Thời điểm tạo tiến trình (FILETIME); 0 khi không mở được (tiến trình hệ thống, vừa thoát)."""
    import ctypes

    handle = kernel32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not handle:
        return 0
    try:
        created, exited, kernel, user = (ctypes.c_ulonglong() for _ in range(4))
        ok = kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)
        )
        return int(created.value) if ok else 0
    finally:
        kernel32.CloseHandle(handle)


def _windows_process_table() -> dict[int, ProcessEntry] | None:
    """Windows không có `/proc`: chụp danh sách tiến trình bằng Toolhelp32.

    Windows không có process group (group = 0) và không gán lại cha khi cha chết: PID cha có thể đã bị
    một tiến trình mới dùng lại. Cha sinh sau con thì coi như con không còn cha, để cây tiến trình của
    worker không nhận nhầm tiến trình lạ.
    """
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPPROCESS, 0)
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return None
    parents: dict[int, int] = {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            # conhost.exe là cửa sổ console của tiến trình cha, không phải việc nó chạy: bỏ, để worker mở
            # trong console riêng vẫn được coi là không có tiến trình con.
            if entry.szExeFile.lower() not in _CONSOLE_HOSTS:
                parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    started = {pid: _windows_started(kernel32, pid) for pid in parents}
    table: dict[int, ProcessEntry] = {}
    for pid, parent in parents.items():
        if parent not in started or (started[parent] and started[pid] and started[parent] > started[pid]):
            parent = 0
        table[pid] = ProcessEntry(pid=pid, parent=parent, group=0, started=started[pid])
    return table


def _windows_resident_gb(pid: int) -> float | None:
    """Working set (bộ nhớ đang nằm trong RAM) của một PID, GiB; None khi không mở được tiến trình."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not handle:
        return None
    try:
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        if not kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return None
        return counters.WorkingSetSize / 1024**3
    finally:
        kernel32.CloseHandle(handle)


def any_process_inside(directory: Path, proc_root: Path = PROC_ROOT) -> bool | None:
    """Có tiến trình nào đang lấy `directory` (hoặc thư mục con) làm thư mục làm việc không.

    Brush và splat-transform chạy với cwd là workspace của attempt. None khi không đọc
    được `/proc`: nơi gọi phải coi là "không chắc", không phải "không có".
    """
    if os.name == "nt" and not proc_root.is_dir():
        return _windows_cwd_inside(directory)
    try:
        entries = [entry for entry in proc_root.iterdir() if entry.name.isdecimal()]
    except OSError:
        return None
    target = directory.resolve()
    for entry in entries:
        try:
            current = Path(os.readlink(entry / "cwd"))
        except OSError:
            continue  # Tiến trình của user khác hoặc vừa thoát.
        if current == target or target in current.parents:
            return True
    return False


def is_link(path: Path) -> bool:
    """Symlink, hoặc junction trên Windows: tạo được không cần quyền admin và `os.walk` vẫn đi vào nó."""
    try:
        info = path.lstat()
    except OSError:  # như `Path.is_symlink()`: không đọc được thì không coi là link
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT


def _windows_cwd_inside(directory: Path) -> bool | None:
    """Windows không có `/proc`: mỗi tiến trình giữ handle tới thư mục làm việc của nó và không cho xoá
    thư mục đó, nên mở thư mục xin quyền DELETE bị từ chối (sharing violation) đúng khi có tiến trình lấy
    nó làm cwd. Kiểm từng thư mục trong cây; lỗi khác thì trả None ("không chắc").
    """
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    invalid = wintypes.HANDLE(-1).value
    delete, share_all, open_existing = 0x00010000, 0x7, 3
    backup_semantics, open_reparse_point = 0x02000000, 0x00200000  # mở được thư mục; không đi theo junction
    directories = [directory]
    for parent, names, _ in os.walk(directory, followlinks=False):
        names[:] = [name for name in names if not is_link(Path(parent) / name)]
        directories.extend(Path(parent) / name for name in names)
    for path in directories:
        handle = kernel32.CreateFileW(
            str(path), delete, share_all, None, open_existing, backup_semantics | open_reparse_point, None
        )
        if handle == invalid:
            error = ctypes.get_last_error()
            if error == 32:  # ERROR_SHARING_VIOLATION: có tiến trình đứng trong thư mục này
                return True
            if error in (2, 3):  # vừa bị xoá giữa lúc liệt kê và lúc mở
                continue
            return None
        kernel32.CloseHandle(handle)
    return False
