"""Wrapper around Pascal Pons' Connect Four solver (classic 6x7 only).

The binary is run as `[binary, "-a"]` (analyze mode): it reads one position per
line on stdin (the moves as digits 1-7, i.e. our column + 1) and prints the
echoed line followed by the 7 column scores, `INVALID` for a full column.
"""

import os
import subprocess
import tempfile

INVALID = -1000
_COLS = 7  # Pons' solver is built for the classic 7-wide board.


def _encode(moves) -> str:
    out = []
    for c in moves:
        if isinstance(c, bool) or not isinstance(c, int) or not (0 <= c < _COLS):
            raise ValueError(f"move must be a column int in [0, {_COLS - 1}], got {c!r}")
        out.append(str(c + 1))
    return "".join(out)


def _parse_line(i, line, expected):
    tokens = line.split()
    n_echo = 1 if expected else 0
    if len(tokens) != n_echo + _COLS:
        raise RuntimeError(
            f"Pons output line {i + 1}: malformed, expected the echoed sequence plus "
            f"{_COLS} integer scores, got {line!r}"
        )
    echoed = tokens[0] if expected else ""
    if echoed != expected:
        raise RuntimeError(
            f"Pons output line {i + 1}: echoed sequence mismatch, expected {expected!r}, got {echoed!r}"
        )
    try:
        scores = [int(t) for t in tokens[n_echo:]]
    except ValueError as exc:
        raise RuntimeError(
            f"Pons output line {i + 1}: could not parse integer scores in {line!r} ({exc})"
        ) from None
    return [None if s == INVALID else s for s in scores]


class PonsSolver:
    """`analyze_many` runs one solver process per call. Without `cwd`, each call
    runs in a fresh empty temporary directory, so no opening book is found.
    """

    def __init__(self, binary, cwd=None):
        binary = os.fspath(binary)
        # The child runs in another directory, and subprocess resolves a relative
        # executable path against the child's cwd: pin any path (anything with a
        # separator) to the caller's cwd now. A bare name keeps its PATH lookup.
        if os.sep in binary or (os.altsep and os.altsep in binary):
            binary = os.path.abspath(binary)
        self.binary = binary
        self.cwd = None if cwd is None else str(cwd)

    def analyze_many(self, move_lists) -> list:
        """Scores (length 7, `None` on full columns) for each move list, in order.

        RuntimeError if the process exits non-zero, prints a different number of
        lines, echoes a different sequence, or prints a line that doesn't parse.
        """
        inputs = [_encode(moves) for moves in move_lists]
        if not inputs:
            return []
        stdin = "".join(line + "\n" for line in inputs)
        if self.cwd is None:
            with tempfile.TemporaryDirectory(prefix="pons_") as tmp:
                proc = self._run(stdin, tmp)
        else:
            proc = self._run(stdin, self.cwd)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Pons solver failed with exit code {proc.returncode}: {proc.stderr.strip()[-500:]!r}"
            )
        lines = proc.stdout.splitlines()
        if len(lines) != len(inputs):
            raise RuntimeError(
                f"Pons solver printed {len(lines)} lines, expected {len(inputs)} "
                f"(stderr: {proc.stderr.strip()[-500:]!r})"
            )
        return [_parse_line(i, line, expected) for i, (line, expected) in enumerate(zip(lines, inputs))]

    def _run(self, stdin, cwd):
        try:
            return subprocess.run(
                [self.binary, "-a"], input=stdin, capture_output=True, text=True, cwd=cwd, check=False,
            )
        except OSError as exc:
            raise RuntimeError(f"could not start Pons solver {self.binary!r}: {exc}") from exc
