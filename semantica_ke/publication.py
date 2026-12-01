"""Publish finished pipeline runs and preserve previous complete snapshots."""

from contextlib import contextmanager
from datetime import datetime
import msvcrt
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory


DEFAULT_ROOT = Path(r"D:\wsbc-website-kb")
RUN_FOLDERS = ("input", "knowledge-base", "pipeline-run-report")


class RunStore:
    """Manage the on-disk run layout on Windows."""

    def __init__(self, root: Path = DEFAULT_ROOT):
        self.root = root.resolve()
        self.active = self.root / "last-pipeline-run"
        self.archives = self.root / "previous-pipeline-runs"
        self.pending = self.root / ".previous-run-pending"

    @contextmanager
    def _locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".publication.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    @staticmethod
    def _validate(run: Path):
        for name in RUN_FOLDERS:
            directory = run / name
            if not directory.is_dir() or not any(path.is_file() for path in directory.rglob("*")):
                raise ValueError(f"Missing artifacts in {directory}")

    def _recover(self):
        if not self.pending.exists():
            return
        if not self.active.exists():
            self.pending.rename(self.active)
            return
        entries = tuple(self.pending.iterdir())
        if all(path.name in RUN_FOLDERS and path.is_dir() and not any(path.iterdir()) for path in entries):
            for directory in entries:
                directory.rmdir()
            self.pending.rmdir()
            return
        timestamp = datetime.fromtimestamp(self.pending.stat().st_mtime)
        stem = timestamp.strftime("pipeline-run-%Y%m%d-%H%M")
        archive = self.archives / stem
        suffix = 2
        while archive.exists():
            archive = self.archives / f"{stem}-{suffix}"
            suffix += 1
        self.pending.rename(archive)

    @contextmanager
    def open_snapshot(self):
        """Hold the publication lock while a reader loads its artifacts."""
        with self._locked():
            self.archives.mkdir(exist_ok=True)
            self._recover()
            self._validate(self.active)
            yield self.active / "knowledge-base"

    @property
    def knowledge_base(self) -> Path:
        """Resolve the active path, recovering an interrupted publication."""
        with self.open_snapshot() as location:
            return location

    def publish(self, candidate: Path) -> Path:
        """Install a validated candidate without changing the source directory."""
        candidate = candidate.resolve()
        if candidate == self.root or self.root.is_relative_to(candidate):
            raise ValueError("Candidate must not contain the run store")
        if any(candidate.is_relative_to(path) for path in (self.active, self.archives, self.pending)):
            raise ValueError("Candidate must be separate from the published and archived runs")
        self._validate(candidate)
        with self._locked():
            self.archives.mkdir(exist_ok=True)
            self._recover()
            with TemporaryDirectory(prefix=".incoming-", dir=self.root) as temp:
                staged = Path(temp) / "candidate"
                staged.mkdir()
                for name in RUN_FOLDERS:
                    copytree(candidate / name, staged / name)
                self._validate(staged)
                if self.active.exists():
                    self.active.rename(self.pending)
                try:
                    staged.rename(self.active)
                except BaseException:
                    self._recover()
                    raise
                self._recover()
        return self.active
