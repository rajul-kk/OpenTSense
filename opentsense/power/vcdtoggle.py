"""Stream 1-bit tb.dut VCD headers and per-signal toggle counts in one binary pass."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

_SCALAR_01 = (48, 49)  # b"0", b"1"
_SCALAR_XZ = (120, 88, 122, 90)  # b"x", b"X", b"z", b"Z"
_VEC_CHARS = frozenset(b"01xXzZ_")
_UINT32_MAX = (1 << 32) - 1


@dataclass(frozen=True)
class SignalEntry:
    """One deduplicated 1-bit VCD signal under the requested scope."""

    id_code: str
    name: str
    alias_count: int


def _is_valid_id(vid: bytes) -> bool:
    return bool(vid) and all(33 <= b <= 126 for b in vid)


def _strip_eol(line: bytes) -> bytes:
    if line.endswith(b"\r\n"):
        return line[:-2]
    if line.endswith(b"\n"):
        return line[:-1]
    return line


def _read_directive_tokens(first_line: bytes, fh) -> list[bytes]:
    toks = first_line.split()
    while not toks or toks[-1] != b"$end":
        nxt = fh.readline()
        if not nxt:
            raise ValueError(f"unterminated VCD directive starting with {toks[:2]!r}")
        toks.extend(nxt.split())
    return toks


def parse_vcd_header(path, scope=("tb", "dut")) -> list[SignalEntry]:
    """Return deduplicated 1-bit signals under `scope` in first-seen order.

    Every signal outside `scope` (e.g. testbench counters/markers in `tb` or `$rootio`)
    and every multi-bit variable is excluded. Aliased 1-bit variables sharing a VCD id
    code are merged, keeping the first hierarchical name and counting all aliases.
    """
    scope_tuple = tuple(scope)
    if not scope_tuple:
        raise ValueError("scope must be non-empty")

    scopes: list[str] = []
    ordered_ids: list[str] = []
    first_name: dict[str, str] = {}
    alias_count: dict[str, int] = {}
    saw_enddefs = False

    with Path(path).open("rb") as fh:
        while True:
            raw = fh.readline()
            if not raw:
                break
            s = raw.strip()
            if not s:
                continue
            if not s.startswith(b"$"):
                raise ValueError(f"unexpected non-directive line in VCD header: {s[:80]!r}")

            toks = _read_directive_tokens(s, fh)
            cmd = toks[0]

            if cmd == b"$enddefinitions":
                if len(toks) != 2 or toks[1] != b"$end":
                    raise ValueError(f"malformed $enddefinitions line: {s[:80]!r}")
                if scopes:
                    raise ValueError(f"unclosed VCD scope(s) at $enddefinitions: {scopes!r}")
                saw_enddefs = True
                break

            if cmd == b"$scope":
                if len(toks) != 4 or toks[-1] != b"$end":
                    raise ValueError(f"malformed $scope directive: {s[:80]!r}")
                scopes.append(toks[2].decode("ascii"))
            elif cmd == b"$upscope":
                if len(toks) != 2 or toks[-1] != b"$end":
                    raise ValueError(f"malformed $upscope directive: {s[:80]!r}")
                if not scopes:
                    raise ValueError("unexpected $upscope with empty scope stack")
                scopes.pop()
            elif cmd == b"$var":
                if len(toks) < 6 or toks[-1] != b"$end":
                    raise ValueError(f"malformed $var directive: {s[:80]!r}")
                try:
                    width = int(toks[2])
                except ValueError as exc:
                    raise ValueError(f"invalid $var width: {toks[2]!r}") from exc
                if width <= 0:
                    raise ValueError(f"non-positive $var width: {width}")
                vid_bytes = toks[3]
                if not _is_valid_id(vid_bytes):
                    raise ValueError(f"invalid VCD id code in $var: {vid_bytes!r}")
                if width == 1 and len(scopes) >= len(scope_tuple) and tuple(scopes[: len(scope_tuple)]) == scope_tuple:
                    vid = vid_bytes.decode("ascii")
                    ref = b"".join(toks[4:-1]).decode("ascii")
                    if not ref:
                        raise ValueError(f"empty signal name in $var: {s[:80]!r}")
                    if vid not in first_name:
                        ordered_ids.append(vid)
                        first_name[vid] = ".".join((*scopes, ref))
                        alias_count[vid] = 1
                    else:
                        alias_count[vid] += 1
            elif cmd in (b"$date", b"$version", b"$timescale", b"$comment"):
                continue
            else:
                raise ValueError(f"unsupported VCD header directive: {cmd!r}")

    if not saw_enddefs:
        raise ValueError(f"{path}: missing $enddefinitions")

    return [SignalEntry(id_code=vid, name=first_name[vid], alias_count=alias_count[vid]) for vid in ordered_ids]


def _build_id_index(ids) -> dict[bytes, int]:
    id_to_idx: dict[bytes, int] = {}
    for idx, item in enumerate(ids):
        if isinstance(item, SignalEntry):
            raw = item.id_code.encode("ascii")
        elif isinstance(item, str):
            raw = item.encode("ascii")
        elif isinstance(item, (bytes, bytearray)):
            raw = bytes(item)
        else:
            raise TypeError(f"unsupported id entry type: {type(item).__name__}")
        if not _is_valid_id(raw):
            raise ValueError(f"invalid VCD id code: {raw!r}")
        if raw in id_to_idx:
            raise ValueError(f"duplicate VCD id code in ids: {raw!r}")
        id_to_idx[raw] = idx
    return id_to_idx


def _validate_vector_line(body: bytes, line_no: int) -> None:
    sp = body.find(32)
    if sp <= 1 or body.find(32, sp + 1) != -1:
        raise ValueError(f"malformed vector VCD line {line_no}: {body[:80]!r}")
    val = body[1:sp]
    vid = body[sp + 1 :]
    if not _is_valid_id(vid) or not val:
        raise ValueError(f"malformed vector VCD line {line_no}: {body[:80]!r}")
    if body[0] in (98, 66):  # b / B
        if not _VEC_CHARS.issuperset(val):
            raise ValueError(f"invalid binary vector value on line {line_no}: {body[:80]!r}")
    else:  # r / R
        try:
            float(val)
        except ValueError as exc:
            raise ValueError(f"invalid real value on line {line_no}: {body[:80]!r}") from exc


def count_toggles(path, ids) -> tuple[np.ndarray, np.ndarray]:
    """Count 0/1 value changes and x/z value changes per signal id in one binary pass.

    Excludes both explicit `$dumpvars ... $end` blocks and the initial timestamp dump
    (e.g. Verilator's first `#<t0>` block or IEEE-1364 `#0` dump). Raises ValueError on
    malformed lines or non-monotonic timestamps.

    Returns:
        (counts, xz_counts): pair of 1-D uint32 arrays aligned with `ids`.
    """
    id_to_idx = _build_id_index(ids)
    n = len(id_to_idx)
    counts = [0] * n
    xz_counts = [0] * n
    last_val = bytearray(n)
    get = id_to_idx.get

    saw_enddefs = False
    counting = False
    saw_dumpvars = False
    in_dumpvars = False
    in_comment = False
    first_ts: int | None = None
    prev_ts: int | None = None
    line_no = 0

    with Path(path).open("rb") as fh:
        for raw in fh:
            line_no += 1
            if raw.startswith(b"$enddefinitions"):
                toks = raw.split()
                while not toks or toks[-1] != b"$end":
                    nxt = fh.readline()
                    if not nxt:
                        raise ValueError("unterminated $enddefinitions directive")
                    line_no += 1
                    toks.extend(nxt.split())
                if len(toks) != 2 or toks[1] != b"$end":
                    raise ValueError(f"malformed $enddefinitions on line {line_no}: {raw[:80]!r}")
                saw_enddefs = True
                break

        if not saw_enddefs:
            raise ValueError(f"{path}: missing $enddefinitions")

        for raw in fh:
            line_no += 1
            n_bytes = len(raw)
            if n_bytes == 0:
                continue
            b0 = raw[0]

            if in_comment:
                if b"$end" in raw:
                    toks = raw.split()
                    if toks[-1] == b"$end":
                        in_comment = False
                continue

            # Hot path 1: scalar 0 or 1 value change (98%+ of lines in gate-level VCDs).
            if b0 == 48 or b0 == 49:
                if raw[-1] == 10:
                    vid = raw[1:-2] if n_bytes >= 2 and raw[-2] == 13 else raw[1:-1]
                else:
                    vid = raw[1:]
                idx = get(vid)
                if idx is not None:
                    if counting:
                        if last_val[idx] != b0:
                            counts[idx] += 1
                            last_val[idx] = b0
                    else:
                        last_val[idx] = b0
                elif not _is_valid_id(vid):
                    raise ValueError(f"malformed scalar VCD line {line_no}: {raw[:80]!r}")
                continue

            # Hot path 2: binary or real vector value change (validated, skipped for 1-bit ids).
            if b0 == 98 or b0 == 66 or b0 == 114 or b0 == 82:
                _validate_vector_line(_strip_eol(raw), line_no)
                continue

            # Timestamp marker #<t>
            if b0 == 35:
                if in_dumpvars:
                    raise ValueError(f"timestamp inside $dumpvars on line {line_no}")
                body = _strip_eol(raw)[1:]
                if not body or not body.isdigit():
                    raise ValueError(f"malformed VCD timestamp on line {line_no}: {raw[:80]!r}")
                ts = int(body)
                if prev_ts is not None and ts < prev_ts:
                    raise ValueError(f"non-monotonic VCD timestamp {ts} < {prev_ts} on line {line_no}")
                prev_ts = ts
                if first_ts is None:
                    first_ts = ts
                    counting = saw_dumpvars and ts > 0
                elif ts > first_ts:
                    counting = True
                continue

            # Blank / whitespace-only line
            if b0 in (10, 13, 32, 9):
                stripped = raw.strip()
                if not stripped:
                    continue
                if stripped.startswith(b"$"):
                    raw = stripped
                    b0 = 36
                else:
                    raise ValueError(f"malformed indented VCD body line {line_no}: {raw[:80]!r}")

            # Scalar x / X / z / Z
            if b0 in _SCALAR_XZ:
                vid = _strip_eol(raw)[1:]
                idx = get(vid)
                norm = 120 if b0 in (120, 88) else 122
                if idx is not None:
                    if counting:
                        if last_val[idx] != norm:
                            xz_counts[idx] += 1
                            last_val[idx] = norm
                    else:
                        last_val[idx] = norm
                elif not _is_valid_id(vid):
                    raise ValueError(f"malformed x/z scalar VCD line {line_no}: {raw[:80]!r}")
                continue

            # Body directives ($dumpvars, $end, $comment, $dumpoff, $dumpon, $dumpall)
            if b0 == 36:
                toks = raw.split()
                cmd = toks[0]
                if cmd == b"$dumpvars":
                    saw_dumpvars = True
                    counting = False
                    if len(toks) == 1:
                        in_dumpvars = True
                    elif toks[-1] == b"$end":
                        for val_tok in toks[1:-1]:
                            if len(val_tok) >= 2 and val_tok[0] in (*_SCALAR_01, *_SCALAR_XZ):
                                idx = get(val_tok[1:])
                                if idx is not None:
                                    v0 = val_tok[0]
                                    last_val[idx] = 120 if v0 in (120, 88) else (122 if v0 in (122, 90) else v0)
                            else:
                                raise ValueError(f"malformed inline $dumpvars token on line {line_no}: {val_tok!r}")
                        if first_ts is None:
                            counting = True
                    else:
                        raise ValueError(f"malformed $dumpvars directive on line {line_no}: {raw[:80]!r}")
                elif cmd == b"$end":
                    if len(toks) != 1:
                        raise ValueError(f"malformed $end on line {line_no}: {raw[:80]!r}")
                    if in_dumpvars:
                        in_dumpvars = False
                        if first_ts is None:
                            counting = True
                    else:
                        raise ValueError(f"unexpected $end on line {line_no}")
                elif cmd == b"$comment":
                    if toks[-1] != b"$end":
                        in_comment = True
                elif cmd in (b"$dumpoff", b"$dumpon", b"$dumpall"):
                    if toks[-1] != b"$end":
                        in_dumpvars = True
                else:
                    raise ValueError(f"unsupported VCD body directive on line {line_no}: {raw[:80]!r}")
                continue

            raise ValueError(f"malformed VCD line {line_no}: {raw[:80]!r}")

    if in_dumpvars:
        raise ValueError(f"{path}: unterminated $dumpvars block at EOF")
    if in_comment:
        raise ValueError(f"{path}: unterminated $comment block at EOF")

    if counts and max(counts) > _UINT32_MAX:
        raise ValueError("toggle count exceeds uint32 range")
    if xz_counts and max(xz_counts) > _UINT32_MAX:
        raise ValueError("x/z change count exceeds uint32 range")

    return np.asarray(counts, dtype=np.uint32), np.asarray(xz_counts, dtype=np.uint32)


def write_signals_tsv(path, signals: list[SignalEntry]) -> None:
    """Write the signal table atomically as UTF-8 LF TSV."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    lines = ["index\tid_code\tname\talias_count\n"]
    lines.extend(f"{i}\t{sig.id_code}\t{sig.name}\t{sig.alias_count}\n" for i, sig in enumerate(signals))
    tmp.write_bytes("".join(lines).encode("utf-8"))
    tmp.replace(target)


def read_signals_tsv(path) -> list[SignalEntry]:
    """Read a signal table written by `write_signals_tsv`."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "index\tid_code\tname\talias_count":
        raise ValueError(f"{path}: invalid signals.tsv header")
    out: list[SignalEntry] = []
    for expected_idx, row in enumerate(lines[1:]):
        parts = row.split("\t")
        if len(parts) != 4 or int(parts[0]) != expected_idx:
            raise ValueError(f"{path}: malformed signals.tsv row {expected_idx}: {row!r}")
        out.append(SignalEntry(id_code=parts[1], name=parts[2], alias_count=int(parts[3])))
    return out
