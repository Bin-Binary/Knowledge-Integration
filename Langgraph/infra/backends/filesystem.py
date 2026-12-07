# infra/backends/filesystem.py
from __future__ import annotations

from pathlib import Path
from typing import Optional

from deepagents.backends import FilesystemBackend
from deepagents.backends.protocol import (
    EditResult,
    FileDownloadResponse,
    FileInfo,
    FileUploadResponse,
    GrepMatch,
    ReadResult,
    WriteResult,
)

from infra.backends.permissions import WorkspacePathGuard


class GuardedFilesystemBackend(FilesystemBackend):
    """
    在 DeepAgents 原生 FilesystemBackend 外层叠加 WorkspacePathGuard：
    - 强制校验读写/编辑/列目录/检索的路径白名单与只读规则；
    - 内置 Windows Win32 扩展路径前缀 (\\\\?\\) 兼容与 UTF-8 容错解码；
    - 越权或 IO 异常时返回结构化错误结果（不抛出未捕获崩溃），让 LLM 自主纠偏。
    """

    @staticmethod
    def _strip_win_prefix(p: Path) -> Path:
        s = str(p)
        if s.startswith("\\\\?\\"):
            return Path(s[4:])
        return p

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
        """兼容 Windows Win32 扩展长度前缀 (\\\\?\\)，防止 deepagents 父类误判 outside root directory"""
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
        self._guard.resolve_and_validate(path, operation="list")
        return super().ls_info(path)

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="read")
            return super().read(file_path, offset=offset, limit=limit)
        except UnicodeDecodeError:
            try:
                target = self._resolve_path(file_path)
                raw_text = target.read_text(encoding="utf-8", errors="replace")
                all_lines = raw_text.splitlines()
                sliced = all_lines[offset : offset + limit]
                numbered = "\n".join(f"{idx + offset + 1:6d}\t{line}" for idx, line in enumerate(sliced))
                header = f"@@ lines {offset + 1}-{offset + len(sliced)} of {len(all_lines)} @@"
                formatted = f"{header}\n{numbered}"

                # 零硬编码：自动适配 ReadResult 的位置参数或字段名
                try:
                    return ReadResult(formatted)  # type: ignore[arg-type]
                except TypeError:
                    fields = getattr(ReadResult, "__dataclass_fields__", None) or getattr(ReadResult, "model_fields", {})
                    for key in ("content", "output", "text"):
                        if key in fields:
                            return ReadResult(**{key: formatted})  # type: ignore[arg-type]
                    return ReadResult(error=f"[UTF-8 Fallback Read]\n{formatted}")
            except Exception as fallback_exc:
                return ReadResult(error=f"Failed to read file: {fallback_exc}")
        except (PermissionError, ValueError, OSError) as exc:
            return ReadResult(error=str(exc))

    def write(self, file_path: str, content: str) -> WriteResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="write")
            return super().write(file_path, content)
        except (PermissionError, ValueError, OSError) as exc:
            return WriteResult(error=str(exc))

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="edit")
            return super().edit(
                file_path,
                old_string=old_string,
                new_string=new_string,
                replace_all=replace_all,
            )
        except (PermissionError, ValueError, OSError) as exc:
            return EditResult(error=str(exc))

    def grep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        try:
            self._guard.resolve_and_validate(path or ".", operation="search")
            return super().grep_raw(pattern, path=path, glob=glob)
        except (PermissionError, ValueError, OSError) as exc:
            return str(exc)

    def glob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        self._guard.resolve_and_validate(path, operation="search")
        return super().glob_info(pattern, path=path)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        responses: list[FileUploadResponse] = []
        for path, data in files:
            try:
                self._guard.resolve_and_validate(path, operation="write")
                responses.extend(super().upload_files([(path, data)]))
            except (PermissionError, ValueError):
                responses.append(FileUploadResponse(path=path, error="permission_denied"))
        return responses

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        responses: list[FileDownloadResponse] = []
        for path in paths:
            try:
                self._guard.resolve_and_validate(path, operation="read")
                responses.extend(super().download_files([path]))
            except (PermissionError, ValueError):
                responses.append(FileDownloadResponse(path=path, error="permission_denied"))
        return responses
