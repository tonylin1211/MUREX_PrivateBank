"""單機鎖及主檔版本索引，完整執行結果由已發布的報告保存。"""
import fcntl
import os
from contextlib import contextmanager
from tempfile import NamedTemporaryFile

from mse.source.reader import Waiting


# 同一輸出目錄一次只允許一個作業，鎖已被持有時立即回報 BUSY。
@contextmanager
def locked(root):
    root.mkdir(exist_ok=True, parents=True)
    with (root / "run.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Waiting("BUSY") from error
        yield


# 先在同一目錄寫完暫存檔再原子替換，避免中途失敗留下截斷的版本索引。
def remember(path, version):
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        tmp.write(version)
    os.replace(tmp.name, path)
