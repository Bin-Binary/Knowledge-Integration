# infra/backends/filesystem.py
from __future__ import annotations

from pathlib import Path
from typing import Optional

from deepagents.backends import FilesystemBackend
from deepagents.backends import filesystem as _da_fs_module
from deepagents.backends.protocol import (
    EditResult,
    FileDownloadResponse,
    FileInfo,
    FileUploadResponse,
    GrepMatch,
    ReadResult,
    WriteResult,
)

from infra.backends.encoding_fallback import fallback_grep_utf8, fallback_read_utf8
from infra.backends.permissions import WorkspacePathGuard

# 幂等、线程安全地为 deepagents.backends.filesystem 的 subprocess.run 注入 UTF-8 容错解码，
# 保留原生 rg 子进程高速检索能力的同时，彻底消除 Windows 下默认 gbk 解码崩溃。
_orig_da_subprocess_run = _da_fs_module.subprocess.run


def _utf8_safe_subprocess_run(*args, **kwargs):
    if kwargs.get("text") or kwargs.get("universal_newlines"):
        kwargs.setdefault("encoding", "utf-8")
        kwargs.setdefault("errors", "replace")
    return _orig_da_subprocess_run(*args, **kwargs)


if getattr(_da_fs_module.subprocess.run, "__name__", "") != "_utf8_safe_subprocess_run":
    _da_fs_module.subprocess.run = _utf8_safe_subprocess_run


class GuardedFilesystemBackend(FilesystemBackend):
    """
    全量受控与跨平台容错文件系统后端（完整覆盖 BackendProtocol 同步与异步契约）：
    - 叠加 WorkspacePathGuard 强制校验白名单与只读规则；
    - 剥离 Windows Win32 扩展长度前缀 (\\\\?\\)；
    - 遇到编码或 IO 异常时自动降级或返回结构化错误，绝不炸穿状态图。
    """

    @staticmethod
    def _strip_win_prefix(p: Path) -> Path:
        s = str(p)
        return Path(s[4:]) if s.startswith("\\\\?\\") else p

    def __init__(
        self,
        root_dir: str | Path,
        guard: WorkspacePathGuard,
        *,
        virtual_mode: bool = True,
    ) -> None:
        clean_root = self._strip_win_prefix(Path(root_dir).resolve())
        super().__init__(root_dir=str(clean_root), virtual_mode=virtual_mode)
        self._guard = guard

    def _resolve_path(self, key: str) -> Path:
        if self.virtual_mode:
            vpath = key if key.startswith("/") else "/" + key
            if ".." in vpath.split("/"):
                raise ValueError(f"Path traversal not allowed: {key}")
            rel = vpath.lstrip("/").replace("\\", "/")
            full = self._strip_win_prefix((self.cwd / rel).resolve())
            try:
                full.relative_to(self._strip_win_prefix(self.cwd))
            except ValueError:
                raise ValueError(f"Path:{full} outside root directory: {self.cwd}") from None
            return full
        return self._strip_win_prefix(super()._resolve_path(key))

    def ls_info(self, path: str) -> list[FileInfo]:
        try:
            self._guard.resolve_and_validate(path, operation="list")
            return super().ls_info(path)
        except (PermissionError, ValueError, OSError):
            return []

    async def als_info(self, path: str) -> list[FileInfo]:
        return self.ls_info(path)

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="read")
            return super().read(file_path, offset=offset, limit=limit)
        except UnicodeError:
            return fallback_read_utf8(self._resolve_path(file_path), file_path, offset=offset, limit=limit)
        except (PermissionError, ValueError, OSError) as exc:
            return ReadResult(error=str(exc))

    async def aread(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        return self.read(file_path, offset=offset, limit=limit)

    def write(self, file_path: str, content: str) -> WriteResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="write")
            return super().write(file_path, content)
        except (PermissionError, ValueError, OSError) as exc:
            return WriteResult(error=str(exc))

    async def awrite(self, file_path: str, content: str) -> WriteResult:
        return self.write(file_path, content)

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="edit")
            return super().edit(file_path, old_string=old_string, new_string=new_string, replace_all=replace_all)
        except UnicodeError:
            try:
                target = self._resolve_path(file_path)
                target.write_text(target.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
                return super().edit(file_path, old_string=old_string, new_string=new_string, replace_all=replace_all)
            except Exception as fallback_exc:
                return EditResult(error=f"Failed to edit file: {fallback_exc}")
        except (PermissionError, ValueError, OSError) as exc:
            return EditResult(error=str(exc))

    async def aedit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        return self.edit(file_path, old_string, new_string, replace_all=replace_all)

    def grep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        try:
            self._guard.resolve_and_validate(path or ".", operation="search")
            return super().grep_raw(pattern, path=path, glob=glob)
        except UnicodeError:
            try:
                target = self._resolve_path(path or "/")
            except Exception as path_exc:
                return str(path_exc)
            return fallback_grep_utf8(
                target,
                self._strip_win_prefix(self.cwd),
                pattern,
                glob=glob,
            )
        except (PermissionError, ValueError, OSError) as exc:
            return str(exc)

    async def agrep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        return self.grep_raw(pattern, path=path, glob=glob)

    def glob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        try:
            self._guard.resolve_and_validate(path, operation="search")
            return super().glob_info(pattern, path=path)
        except (PermissionError, ValueError, OSError):
            return []

    async def aglob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        return self.glob_info(pattern, path=path)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        responses: list[FileUploadResponse] = []
        for path, data in files:
            try:
                self._guard.resolve_and_validate(path, operation="write")
                responses.extend(super().upload_files([(path, data)]))
            except (PermissionError, ValueError, OSError):
                responses.append(FileUploadResponse(path=path, error="permission_denied"))
        return responses

    async def aupload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        return self.upload_files(files)

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        responses: list[FileDownloadResponse] = []
        for path in paths:
            try:
                self._guard.resolve_and_validate(path, operation="read")
                responses.extend(super().download_files([path]))
            except (PermissionError, ValueError, OSError):
                responses.append(FileDownloadResponse(path=path, error="permission_denied"))
        return responses

    async def adownload_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        return self.download_files(paths)
