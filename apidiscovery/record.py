"""record — PERSIST kết luận của một skill PHÁN ĐOÁN (.md) vào RUN_DIR.

Các skill như app-analyzer / error-mining / seeding không có script I/O riêng: AI
suy luận rồi gọi module này để GHI kết luận thành artifact kiểm soát được trong
folder target. `learn` sẽ gom các artifact này vào knowledge.json -> lần chạy sau
tự nạp (per-skill learning), giống cơ chế của skill `learn`.

Dùng:
  python -m apidiscovery.record --run-dir R --name app_model   --json '{...}'
  python -m apidiscovery.record --run-dir R --name error_rules --data-file out.json

An toàn: chỉ ghi JSON object vào <run_dir>/<name>.json; tên nằm trong allowlist.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

# Artifact các skill phán đoán được phép ghi (tên file = <name>.json).
KNOWN = {
    "app_model",      # app-analyzer: tóm tắt app + entity/lifecycle + cây menu (prior)
    "error_rules",    # error-mining: non-2xx -> nghĩa (precond/authz/antibot) + cách thoả
    "seeding_plan",   # seeding: đường seed đa-role + endpoint mở khoá được
    "coverage",       # coverage-reconciler: overlap kênh, shadow/zombie
    "guess_candidates",  # endpoint-guessing: ứng viên + kết quả probe
    "spec_inference",    # spec-mining: spec phân quyền ngụ ý + mâu thuẫn
}


def _coerce(data_str: str | None, data_file: str | None):
    if data_file:
        data_str = pathlib.Path(data_file).read_text(encoding="utf-8")
    if data_str is None:
        raise SystemExit("Thiếu dữ liệu: truyền --json hoặc --data-file.")
    try:
        obj = json.loads(data_str)
    except json.JSONDecodeError as e:
        raise SystemExit("JSON không hợp lệ: %s" % e)
    if not isinstance(obj, dict):
        raise SystemExit("Artifact phải là JSON object (dict), nhận %s." % type(obj).__name__)
    return obj


def record(run_dir: str, name: str, obj: dict) -> pathlib.Path:
    """Ghi obj -> <run_dir>/<name>.json (pretty, UTF-8). Trả path."""
    if name not in KNOWN:
        raise SystemExit("Tên artifact lạ %r. Hợp lệ: %s" % (name, ", ".join(sorted(KNOWN))))
    out = pathlib.Path(run_dir) / ("%s.json" % name)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main(argv=None) -> None:
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="apidiscovery.record")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--name", required=True, help="artifact: %s" % ", ".join(sorted(KNOWN)))
    p.add_argument("--json", dest="json_str")
    p.add_argument("--data-file")
    a = p.parse_args(argv)
    obj = _coerce(a.json_str, a.data_file)
    out = record(a.run_dir, a.name, obj)
    print("recorded %s -> %s (%d khoá)" % (a.name, out, len(obj)))


if __name__ == "__main__":
    main()
