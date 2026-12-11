"""Incremental reader for the scalar and vector VCD emitted by Icarus."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Transition:
    time_fs: int
    signal: str
    value: str


def picoseconds(time_fs):
    whole,remainder = divmod(time_fs,1000)
    return whole if not remainder else time_fs/1000


class VCDReader:
    """Retain parser state across flushes, including an incomplete trailing line."""

    _SCALES = {"s":10**15,"ms":10**12,"us":10**9,"ns":10**6,"ps":1000,"fs":1}

    def __init__(self, name_filter=None, *, include_events=False, on_transition=None):
        self._filter = name_filter
        self._include_events = include_events
        self._offset = 0
        self._tail = b""
        self._statement = []
        self._scope = []
        self._vectors = {}
        self._header = True
        self._tick_fs = 1000
        self._time_fs = 0
        self.signals = {}
        self.transitions = []
        self._emit = on_transition if on_transition is not None else self._record

    def read(self, path, *, final=False):
        with path.open("rb") as source:
            source.seek(self._offset)
            chunk = source.read()
            self._offset = source.tell()
        lines = (self._tail+chunk).split(b"\n")
        self._tail = b"" if final else lines.pop()
        for line in lines:
            self._consume(line.decode("ascii",errors="replace").strip())

    def _record(self, time_fs, signal, value):
        self.transitions.append(Transition(time_fs, signal, value))

    def _consume(self, line):
        if not line:
            return
        if self._header:
            self._statement.extend(line.split())
            if not self._statement or self._statement[-1]!="$end":
                return
            fields,self._statement = self._statement,[]
            self._directive(fields)
            return
        if line.startswith("#"):
            self._time_fs = int(line[1:])*self._tick_fs
            return
        if line[0] in "bB":
            value,code = line[1:].split(maxsplit=1)
        elif line[0] in "01xzXZ":
            value,code = line[0],line[1:]
        else:
            return
        value = value.lower()
        for name,width in self._vectors.get(code,()):
            pad = value[0] if value[0] in "xz" else "0"
            self._emit(self._time_fs, name, value.rjust(width, pad))

    def _directive(self, fields):
        kind = fields[0]
        if kind=="$scope":
            self._scope.append(fields[2])
        elif kind=="$upscope":
            self._scope.pop()
        elif kind=="$timescale":
            spec = "".join(fields[1:-1])
            split = next(i for i,c in enumerate(spec) if c.isalpha())
            self._tick_fs = int(spec[:split])*self._SCALES[spec[split:]]
        elif kind == "$var" and fields[1] not in ("real", "realtime", "string"):
            if fields[1] == "event" and not self._include_events:
                return
            path = ".".join([*self._scope,fields[4].lstrip("\\")])
            name = path if self._filter is None else self._filter(path)
            if name is not None:
                width = int(fields[2])
                self.signals[name] = width
                self._vectors.setdefault(fields[3],[]).append((name,width))
        elif kind=="$enddefinitions":
            self._header = False


def read_traces(path):
    """Read a complete dump without retaining the live transition buffer."""
    traces = {}

    def store(time_fs, signal, value):
        traces.setdefault(signal, []).append((picoseconds(time_fs), value))

    reader = VCDReader(include_events=True, on_transition=store)
    with path.open(encoding="ascii", errors="replace") as source:
        for line in source:
            reader._consume(line.strip())
    return {name: traces.get(name, []) for name in reader.signals}
