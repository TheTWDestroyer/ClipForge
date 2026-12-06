"""Follow a growing text log (like `tail -f`), surviving truncation and replacement."""
from pathlib import Path


class LogTail:
    def __init__(self, path):
        self.path = Path(path)
        self.pos = None  # None until the first poll, which starts at end-of-file
        self.ino = None
        self.buf = b""

    def poll(self):
        """New complete lines since the last poll."""
        try:
            st = self.path.stat()
        except OSError:
            if self.pos is None:
                self.pos = 0  # missing at start: read it from the beginning once it appears
            return []
        if self.pos is None:
            self.pos, self.ino = st.st_size, st.st_ino
        elif st.st_size < self.pos or st.st_ino != self.ino:
            # truncated or replaced (game restart). Not st_ctime: on POSIX it changes on every append
            self.pos, self.ino, self.buf = 0, st.st_ino, b""
        if st.st_size == self.pos:
            return []
        with open(self.path, "rb") as fh:
            fh.seek(self.pos)
            data = fh.read()
        self.pos += len(data)
        *lines, self.buf = (self.buf + data).split(b"\n")
        return [ln.rstrip(b"\r").decode("utf-8", errors="replace") for ln in lines]
