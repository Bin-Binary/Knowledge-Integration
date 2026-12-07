# infra/backends/filesystem.py
from __future__ import annotations

import fnmatch
import re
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
    全量受控与跨平台容错文件系统后端（完整覆盖 BackendProtocol 同步与异步契约）：
    1. 路径安全：叠加 WorkspacePathGuard，防路径穿越、敏感文件泄露与只读目录篡改；
    2. Windows 兼容：剥离 Win32 扩展长度前缀 (\\\\?\\)，彻底消除 outside root directory 误判；
    3. 编码与 IO 免疫：全量覆盖 read/edit/grep/ls/glob 的同步与异步入口，遇到 GBK/非 UTF-8 文件自动容错降级，
       任何 IO/权限/校验异常均转化为结构化错误返回给 LLM 自主纠偏，绝不炸穿状态图。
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

    # ------------------------------------------------------------------
    # 1. 列目录（ls_info / als_info）
    # ------------------------------------------------------------------
    def ls_info(self, path: str) -> list[FileInfo]:
        try:
            self._guard.resolve_and_validate(path, operation="list")
            return super().ls_info(path)
        except (PermissionError, ValueError, OSError):
            return []

    async def als_info(self, path: str) -> list[FileInfo]:
        return self.ls_info(path)

    # ------------------------------------------------------------------
    # 2. 文件读取（read / aread）
    # ------------------------------------------------------------------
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

    async def aread(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        return self.read(file_path, offset=offset, limit=limit)

    # ------------------------------------------------------------------
    # 3. 文件写入（write / awrite）
    # ------------------------------------------------------------------
    def write(self, file_path: str, content: str) -> WriteResult:
        try:
            self._guard.resolve_and_validate(file_path, operation="write")
            return super().write(file_path, content)
        except (PermissionError, ValueError, OSError) as exc:
            return WriteResult(error=str(exc))

    async def awrite(self, file_path: str, content: str) -> WriteResult:
        return self.write(file_path, content)
    # ------------------------------------------------------------------
    # 4. 文件局部编辑（edit / aedit）
    # ------------------------------------------------------------------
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
        except UnicodeDecodeError:
            try:
                target = self._resolve_path(file_path)
                normalized_text = target.read_text(encoding="utf-8", errors="replace")
                target.write_text(normalized_text, encoding="utf-8")
                return super().edit(
                    file_path,
                    old_string=old_string,
                    new_string=new_string,
                    replace_all=replace_all,
                )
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

    # ------------------------------------------------------------------
    # 5. 正则内容检索（grep_raw / agrep_raw）
    # ------------------------------------------------------------------
    def grep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        try:
            self._guard.resolve_and_validate(path or ".", operation="search")
            return super().grep_raw(pattern, path=path, glob=glob)
        except UnicodeDecodeError:
            try:
                regex = re.compile(pattern)
                base = self._resolve_path(path or "/")
                matches: list[GrepMatch] = []
                files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
                clean_cwd = self._strip_win_prefix(self.cwd)
                for fp in files:
                    if ".git" in fp.parts:
                        continue
                    if glob and not fnmatch.fnmatch(fp.name, glob):
                        continue
                    rel_vpath = "/" + self._strip_win_prefix(fp).relative_to(clean_cwd).as_posix()
                    text = fp.read_text(encoding="utf-8", errors="replace")
                    for line_no, line in enumerate(text.splitlines(), start=1):
                        if regex.search(line):
                            matches.append(GrepMatch(path=rel_vpath, line=line_no, text=line))
                            if len(matches) >= 500:
                                return matches
                return matches
            except Exception as fallback_exc:
                return f"Grep search failed: {fallback_exc}"
        except (PermissionError, ValueError, OSError) as exc:
            return str(exc)

    async def agrep_raw(
        self,
        pattern: str,
        path: Optional[str] = None,
        glob: Optional[str] = None,
    ) -> list[GrepMatch] | str:
        return self.grep_raw(pattern, path=path, glob=glob)

    # ------------------------------------------------------------------
    # 6. 通配符文件检索（glob_info / aglob_info）
    # ------------------------------------------------------------------
    def glob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        try:
            self._guard.resolve_and_validate(path, operation="search")
            return super().glob_info(pattern, path=path)
        except (PermissionError, ValueError, OSError):
            return []

    async def aglob_info(self, pattern: str, path: str = "/") -> list[FileInfo]:
        return self.glob_info(pattern, path=path)

    # ------------------------------------------------------------------
    # 7. 批量文件传输（upload_files / download_files 及异步对应）
    # ------------------------------------------------------------------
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
