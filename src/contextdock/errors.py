"""Actionable errors shared by local clients without disclosing private data."""

import sqlite3


class MemoryVersionConflict(ValueError):
    def __init__(self, memory_id: int, current_revision: int):
        self.memory_id = memory_id
        self.current_revision = current_revision
        super().__init__(
            f"Memory changed. Memory #{memory_id} now has current_revision={current_revision}. "
            "Review the current record before editing."
        )


def describe_error(error, zh=False):
    """Return a safe message for filesystem and database errors at UI boundaries."""
    if isinstance(error, sqlite3.Error):
        code = getattr(error, "sqlite_errorcode", 0) or 0
        if code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or str(error).startswith(
            "Journal busy."
        ):
            return (
                "数据库正忙。请等待其他写入完成，再重试。"
                if zh
                else "Database busy. Wait for the other writer to finish and retry."
            )
        return (
            "无法访问数据库。请检查数据目录和磁盘空间。"
            if zh
            else "Cannot access the database. Check the data folder and free space."
        )
    if isinstance(error, FileNotFoundError):
        return (
            "找不到文件、目录或程序。请检查路径与安装状态。"
            if zh
            else "File, folder or program not found. Check the path and installation."
        )
    if isinstance(error, FileExistsError):
        return (
            "目标已存在。请选择新的文件名。"
            if zh
            else "Destination already exists. Choose a new filename."
        )
    if isinstance(error, PermissionError):
        return (
            "访问被拒绝。请检查文件或目录权限。"
            if zh
            else "Access denied. Check file and folder permissions."
        )
    if isinstance(error, OSError):
        return (
            "操作失败。请检查路径、权限及端口占用情况。"
            if zh
            else "Operation failed. Check paths, permissions and port availability."
        )
    return str(error)
