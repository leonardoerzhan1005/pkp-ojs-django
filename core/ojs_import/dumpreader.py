"""Streaming reader for mysqldump files (no MySQL server needed).

    reader = DumpReader("journal.sql.gz", tables={"journals", "users"})
    rows = reader.rows("users")   # list of dicts {column: value}

Values: None for NULL, str for quoted strings (MySQL escapes decoded), int/float for numbers.
"""
import gzip
import re

_CREATE = re.compile(r"^CREATE TABLE `(\w+)` \(")
_COLUMN = re.compile(r"^\s+`(\w+)`")
_INSERT = re.compile(r"^INSERT INTO `(\w+)` (?:\([^)]*\) )?VALUES ")
_TOKEN = re.compile(r"'((?:[^'\\]|\\.)*)'|(NULL)|(0x[0-9A-Fa-f]+)|(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)|(\()|(\))|(,)|(;)|_binary ", re.S)
_ESC = {"0": "\0", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a"}
_ESC_RE = re.compile(r"\\(.)", re.S)


def _unescape(s):
    if "\\" not in s:
        return s
    return _ESC_RE.sub(lambda m: _ESC.get(m.group(1), m.group(1)), s)


def _parse_values(text):
    row, rows, depth = None, [], 0
    for m in _TOKEN.finditer(text):
        q, null, hexv, num, op, cl, comma, semi = m.groups()
        if op:
            row, depth = [], 1
        elif cl:
            rows.append(row)
            row, depth = None, 0
        elif semi:
            break
        elif comma or row is None:
            continue
        elif q is not None:
            row.append(_unescape(q))
        elif null:
            row.append(None)
        elif hexv:
            row.append(bytes.fromhex(hexv[2:]).decode("utf-8", "replace"))
        elif num is not None:
            row.append(float(num) if ("." in num or "e" in num.lower()) else int(num))
    return rows


class DumpReader:
    def __init__(self, path, tables=None):
        self.columns, self.data = {}, {}
        opener = gzip.open if str(path).endswith(".gz") else open
        current = None
        with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if current is not None:
                    m = _COLUMN.match(line)
                    if m:
                        self.columns[current].append(m.group(1))
                        continue
                    if line.startswith(")"):
                        current = None
                    continue
                m = _CREATE.match(line)
                if m:
                    current = m.group(1)
                    self.columns[current] = []
                    continue
                m = _INSERT.match(line)
                if m:
                    table = m.group(1)
                    if tables is not None and table not in tables:
                        continue
                    cols = self.columns[table]
                    bucket = self.data.setdefault(table, [])
                    for values in _parse_values(line[m.end():]):
                        bucket.append(dict(zip(cols, values)))

    def rows(self, table):
        return self.data.get(table, [])

    def settings(self, table, key, value_col="setting_value"):
        """Group *_settings rows: {object_id: {setting_name: {locale: value}}}."""
        out = {}
        for r in self.rows(table):
            out.setdefault(r[key], {}).setdefault(r["setting_name"], {})[r.get("locale") or ""] = r[value_col]
        return out
