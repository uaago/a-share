"""纯 Python 标准库 HTTP 客户端（重试/退避/防连接复用断开）与 CSIndex BIFF8 XLS 解析器。"""

from __future__ import annotations

import json
import logging
import struct
import time
import urllib.error
import urllib.request

LOGGER = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def http_get_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 12,
    retries: int = 3,
    backoff: float = 0.8,
) -> bytes:
    """带重试、指数退避与 Connection: close 的稳健 GET 请求。"""
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Connection": "close",
    }
    if headers:
        hdrs.update(headers)

    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (400, 401, 403, 404):
                raise
        except Exception as exc:
            last_err = exc
        if attempt + 1 < retries:
            time.sleep(backoff * (attempt + 1))

    assert last_err is not None
    raise last_err


def http_get_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 12,
    retries: int = 3,
    encoding: str = "utf-8",
) -> str:
    raw = http_get_bytes(url, headers=headers, timeout=timeout, retries=retries)
    return raw.decode(encoding, errors="replace")


def http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 12,
    retries: int = 3,
) -> dict | list:
    text = http_get_text(url, headers=headers, timeout=timeout, retries=retries)
    return json.loads(text)


def safe_float(val: object) -> float | None:
    if val is None or val == "-" or val == "" or val == "--":
        return None
    if isinstance(val, str):
        cleaned = val.replace(",", "").replace("%", "").strip()
        if not cleaned or cleaned in ("-", "--"):
            return None
        val = cleaned
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def parse_biff8_xls(raw: bytes) -> list[list[object]]:
    """纯标准库解析中证指数官网发布的 BIFF8 格式 .xls 指标表（零第三方依赖）。"""
    if len(raw) < 512 or raw[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("不是有效的 OLE2 BIFF8 XLS 文件")

    sec_size = 1 << struct.unpack_from("<H", raw, 30)[0]
    first_dir_sec = struct.unpack_from("<I", raw, 48)[0]

    fat_secs = [s for s in struct.unpack_from("<109I", raw, 76) if s < 0xFFFFFFFC]
    fat: list[int] = []
    for fs in fat_secs:
        off = (fs + 1) * sec_size
        if off + sec_size <= len(raw):
            fat.extend(struct.unpack_from(f"<{sec_size // 4}I", raw, off))

    def read_chain(start_sec: int) -> bytes:
        out = bytearray()
        sec = start_sec
        visited: set[int] = set()
        while sec < 0xFFFFFFFC and sec not in visited and sec < len(fat):
            visited.add(sec)
            off = (sec + 1) * sec_size
            out.extend(raw[off : off + sec_size])
            sec = fat[sec]
        return bytes(out)

    dir_bytes = read_chain(first_dir_sec)
    wb_data: bytes | None = None
    for idx in range(0, len(dir_bytes), 128):
        entry = dir_bytes[idx : idx + 128]
        if len(entry) < 128:
            break
        name_len = struct.unpack_from("<H", entry, 64)[0]
        name = entry[: max(0, name_len - 2)].decode("utf-16le", errors="ignore")
        if name.lower() in ("workbook", "book"):
            start_s = struct.unpack_from("<I", entry, 116)[0]
            size = struct.unpack_from("<I", entry, 120)[0]
            wb_data = read_chain(start_s)[:size]
            break

    if wb_data is None:
        raise ValueError("XLS 文件中未找到 Workbook 数据流")

    records: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 4 <= len(wb_data):
        rec_id, rec_len = struct.unpack_from("<HH", wb_data, pos)
        payload = wb_data[pos + 4 : pos + 4 + rec_len]
        pos += 4 + rec_len
        if rec_id == 0x003C and records:  # CONTINUE
            records[-1] = (records[-1][0], records[-1][1] + payload)
        else:
            records.append((rec_id, payload))

    def decode_rk(rk: int) -> float:
        is_div100 = bool(rk & 1)
        is_int = bool(rk & 2)
        if is_int:
            val = struct.unpack("<i", struct.pack("<I", rk & 0xFFFFFFFC))[0] >> 2
        else:
            val = struct.unpack("<d", struct.pack("<II", 0, rk & 0xFFFFFFFC))[0]
        return val / 100.0 if is_div100 else float(val)

    sst: list[str] = []
    cells: dict[tuple[int, int], object] = {}

    for rec_id, payload in records:
        if rec_id == 0x00FC and len(payload) >= 8:  # SST
            _, unique_count = struct.unpack_from("<II", payload, 0)
            p = 8
            for _ in range(unique_count):
                if p + 3 > len(payload):
                    break
                cch = struct.unpack_from("<H", payload, p)[0]
                flags = payload[p + 2]
                p += 3
                rich_runs = 0
                ext_len = 0
                if flags & 0x08:
                    rich_runs = struct.unpack_from("<H", payload, p)[0]
                    p += 2
                if flags & 0x04:
                    ext_len = struct.unpack_from("<I", payload, p)[0]
                    p += 4
                if flags & 0x01:
                    text = payload[p : p + cch * 2].decode("utf-16le", errors="replace")
                    p += cch * 2
                else:
                    text = payload[p : p + cch].decode("latin1", errors="replace")
                    p += cch
                p += rich_runs * 4 + ext_len
                sst.append(text)
        elif rec_id == 0x00FD and len(payload) >= 10:  # LABELSST
            r, c, _, sst_idx = struct.unpack_from("<HHHI", payload, 0)
            cells[(r, c)] = sst[sst_idx] if sst_idx < len(sst) else ""
        elif rec_id == 0x0203 and len(payload) >= 14:  # NUMBER
            r, c, _ = struct.unpack_from("<HHH", payload, 0)
            cells[(r, c)] = struct.unpack_from("<d", payload, 6)[0]
        elif rec_id == 0x027E and len(payload) >= 10:  # RK
            r, c, _, rk = struct.unpack_from("<HHHI", payload, 0)
            cells[(r, c)] = decode_rk(rk)
        elif rec_id == 0x00BD and len(payload) >= 12:  # MULRK
            r, c_first = struct.unpack_from("<HH", payload, 0)
            c_last = struct.unpack_from("<H", payload, len(payload) - 2)[0]
            for offset_idx, c in enumerate(range(c_first, c_last + 1)):
                rk_off = 4 + offset_idx * 6 + 2
                if rk_off + 4 <= len(payload) - 2:
                    rk = struct.unpack_from("<I", payload, rk_off)[0]
                    cells[(r, c)] = decode_rk(rk)

    if not cells:
        return []
    max_r = max(r for r, _ in cells)
    max_c = max(c for _, c in cells)
    return [[cells.get((r, c), "") for c in range(max_c + 1)] for r in range(max_r + 1)]
