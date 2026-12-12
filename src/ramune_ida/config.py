"""Server configuration."""

from __future__ import annotations

import os

from pydantic import BaseModel

ENV_DATA_DIR = "RAMUNE_DATA_DIR"
DEFAULT_DATA_DIR = "~/.ramune-ida"


class ServerConfig(BaseModel):
    worker_python: str = "python"
    worker_mem_limit: int = 0  # bytes, per worker; 0 = unlimited
    soft_limit: int = 4
    hard_limit: int = 8
    auto_save_interval: float = 300.0
    # 空闲这么多秒、且没有进行中任务的 worker：保存后回收，释放内存和实例名额（磁盘上的 idb 留着，
    # 下次用到自动重开）。0 = 关闭。防止调用方（如平台）归档项目却没调 close_project 时 worker 常驻泄露。
    idle_timeout: float = 1800.0
    data_dir: str = DEFAULT_DATA_DIR
    output_max_length: int = 20_000
    output_preview_length: int = 3_000
    output_max_per_project: int = 100
    plugins_enabled: bool = True
    exclude_tags: tuple[str, ...] = ()
    local_mode: bool = False

    @property
    def resolved_data_dir(self) -> str:
        return os.path.expanduser(self.data_dir)

    @property
    def resolved_work_base_dir(self) -> str:
        return os.path.join(self.resolved_data_dir, "projects")

    @property
    def resolved_plugin_dir(self) -> str | None:
        path = os.path.join(self.resolved_data_dir, "plugins")
        return path if os.path.isdir(path) else None
