"""A small JSON file cache, safe to use from worker threads."""
import json
import os
import tempfile
import threading
from pathlib import Path


class JsonCache:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data = {}
        self.reload()

    def reload(self):
        """Re-reads the file, for a long-running process whose copy may be older than another's save."""
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            data = None
        with self._lock:
            if isinstance(data, dict):
                self._data = data

    def get(self, key):
        with self._lock:
            return self._data.get(key)

    def set(self, key, value):
        with self._lock:
            self._data[key] = value

    def save(self):
        with self._lock:
            text = json.dumps(self._data, ensure_ascii=False, indent=0)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=f".{self.path.stem}-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(text)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
