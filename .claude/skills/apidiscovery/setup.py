"""setup — BOOTSTRAP cho skill /apidiscovery (bước 0): dựng run-dir + lấy/chuẩn hoá account.

Đây là script skill co-located (giống session.py, harvest.py…) để /apidiscovery TỰ CHỦ,
không cần "CLI package" riêng. In `Run folder : <RUN_DIR>` để các bước sau dùng.

  python .claude/skills/apidiscovery/setup.py --url <URL> [--add-account "role:user[:secret]"]...
  - Không có account cho target -> in NEED_ACCOUNTS + template, exit(2) để AI hỏi người dùng.
  - --add-account (lặp): khai báo nhanh, tự chuẩn hoá về đúng schema.
  - --accounts <file>: dùng file ở nơi khác (cũng được chuẩn hoá khi nạp).
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import argparse

from apidiscovery.cli import build_config, ensure_accounts, load_accounts_file, run_manifest
from apidiscovery.workspace import Workspace


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="apidiscovery-setup")
    p.add_argument("--url", help="base URL mục tiêu")
    p.add_argument("--accounts", help="(tùy chọn) file accounts ở nơi khác")
    p.add_argument("--output-root", default="runs")
    p.add_argument("--add-account", action="append", metavar="ROLE:USER[:SECRET]", default=[],
                   help="khai báo thêm account (lặp); kiểu lỏng, tự chuẩn hoá")
    p.add_argument("--api-url", help="base URL của API nếu KHÁC origin UI (SPA tách FE/BE)")
    p.add_argument("--allowed-host", action="append", default=[],
                   help="netloc khác được phép bắt khi crawl (cross-origin; lặp)")
    a = p.parse_args(argv)

    base_url = a.url
    if not base_url and a.accounts:
        base_url, _ = load_accounts_file(a.accounts)
    if not base_url:
        raise SystemExit("Thiếu base_url: truyền --url.")

    try:
        file_url, accounts = ensure_accounts(base_url, a.accounts, a.output_root,
                                             add_accounts=a.add_account)
    except ValueError as e:
        raise SystemExit("Account không hợp lệ: %s" % e)
    base_url = base_url or file_url
    if not accounts:
        raise SystemExit("File accounts rỗng — thêm ít nhất 1 role.")

    config = build_config(base_url, accounts, output_root=a.output_root)
    ws = Workspace.for_target(base_url, a.output_root)
    ws.write_json("run_manifest.json", run_manifest(config, str(ws.run_dir)))

    # Cross-origin (SPA tách FE/BE): ghi api_url + allowed_hosts vào target.json của slug.
    if a.api_url or a.allowed_host:
        from urllib.parse import urlsplit
        from apidiscovery.targetkit import load_target_config, save_target_config
        tdir = str(pathlib.Path(ws.run_dir).parent)
        tc = load_target_config(tdir)
        hosts = set(tc.allowed_hosts) | set(a.allowed_host)
        if a.api_url:
            tc.api_url = a.api_url
            hosts.add(urlsplit(a.api_url).netloc)
        tc.allowed_hosts = sorted(h for h in hosts if h)
        save_target_config(tdir, tc)

    print("Target     :", base_url)
    print("Roles      :", ", ".join(x.role.name for x in config.accounts) or "(none)")
    print("Run folder :", ws.run_dir)


if __name__ == "__main__":
    main()
