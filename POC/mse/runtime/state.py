"""單機鎖及主檔版本索引，完整執行結果由已發布的報告保存。"""
import fcntl
import os
from contextlib import contextmanager
from tempfile import NamedTemporaryFile

from mse.source.reader import Waiting


@contextmanager
def locked(root):
    root.mkdir(exist_ok=True, parents=True)
    with (root / "run.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Waiting("BUSY") from error
        yield


def remember(path, version):
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        tmp.write(version)
    os.replace(tmp.name, path)
