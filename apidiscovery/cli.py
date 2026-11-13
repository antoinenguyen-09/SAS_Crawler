"""CLI: chạy agent để crawl một URL với danh sách account/role cho trước.

Trạng thái: CLI dựng nền cho một lần chạy (config + workspace + manifest).
Pipeline discovery thật do AI điều phối theo skill (.claude/skills/api-discovery)
— các bước login/harvest/probe/seed/report chạy bằng script trong skill folders.

Secret: KHÔNG lưu plaintext vào config/manifest. Dùng `secret_env` (tên biến môi
trường) cho mật khẩu thật; `secret` inline chỉ để demo và được tham chiếu là
'inline' (giá trị thật resolve ở bước login — script skill `session`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from apidiscovery.config import AccountInput, RunConfig
from apidiscovery.engine.orchestrator import Orchestrator
from apidiscovery.models.identity import Credential, Role


def build_config(
    base_url: str, accounts: list[dict], output_root: str = "runs"
) -> RunConfig:
    """Dựng RunConfig từ url + danh sách account dict. Hàm thuần (dễ test).

    Mỗi account: {role, rank?, username, secret? | secret_env?}.
    """
    account_inputs: list[AccountInput] = []
    for a in accounts:
        role = Role(name=a["role"], rank=a.get("rank", 0))
        if a.get("secret_env"):
            secret_ref = "env:%s" % a["secret_env"]
        else:
            secret_ref = "inline"  # KHÔNG lưu plaintext trong model
        cred = Credential(username=a["username"], secret_ref=secret_ref)
        account_inputs.append(AccountInput(role=role, credential=cred))
    return RunConfig(base_url=base_url, accounts=account_inputs, output_root=output_root)


def run_manifest(config: RunConfig, run_dir: str) -> dict:
    """Bản ghi tóm tắt một lần chạy (an toàn để ghi ra đĩa — không có secret)."""
    return {
        "base_url": config.base_url,
        "output_root": config.output_root,
        "run_dir": run_dir,
        "accounts": [
            {"role": a.role.name, "rank": a.role.rank,
             "username": a.credential.username, "secret_ref": a.credential.secret_ref}
            for a in config.accounts
        ],
        "status": "ready: workspace + accounts sẵn sàng — discovery do AI điều phối qua skill apidiscovery",
    }


def load_accounts_file(path: str) -> tuple[str, list[dict]]:
    """Đọc file JSON {base_url, accounts:[...]}. Trả (base_url, accounts)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("base_url", ""), data.get("accounts", [])


def accounts_template(base_url: str) -> dict:
    """Template accounts.json cho người dùng điền (lưu trong folder target).

    secret_env = TÊN biến môi trường chứa mật khẩu (KHÔNG ghi mật khẩu vào file).
    """
    return {
        "_huong_dan": "Điền account thật rồi chạy lại /apidiscovery. MẬT KHẨU có 2 cách "
                      "(dùng MỘT cho mỗi account): (1) 'secret' = mật khẩu THẲNG trong file "
                      "(tiện; file nằm trong runs/ đã gitignore nên KHÔNG lên git); "
                      "(2) 'secret_env' = TÊN biến môi trường (an toàn hơn, không ghi mật "
                      "khẩu xuống đĩa).",
        "base_url": base_url,
        "accounts": [
            {"role": "admin", "rank": 3, "username": "admin@example.com", "secret": "mat-khau-cua-admin"},
            {"role": "user", "rank": 1, "username": "user@example.com", "secret_env": "USER_PW"},
        ],
    }


def _write_accounts(path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_accounts(base_url: str, accounts_arg: str | None, output_root: str,
                    add_accounts: list | None = None) -> tuple[str, list[dict]]:
    """Định vị + CHUẨN HOÁ accounts THEO TARGET; cho phép khai báo thêm; nếu chưa có -> hỏi.

    Thứ tự:
      1) --accounts <file> tường minh.
      2) runs/<slug>/accounts.json (vị trí chuẩn: cô lập theo target, gitignore).
    `add_accounts` (từ --add-account) = khai báo thêm kiểu lỏng ('role:user:secret'…),
    được CHUẨN HOÁ về đúng định dạng rồi merge vào file target.
    Không có account nào -> ghi template + in 'NEED_ACCOUNTS' + exit(2) để AI hỏi người dùng.
    """
    from apidiscovery import accounts as acc
    from apidiscovery.workspace import accounts_path_for

    if accounts_arg:                                   # file tường minh -> chuẩn hoá luôn
        file_url, items = load_accounts_file(accounts_arg)
        norm = acc.normalize_accounts(items, base_url or file_url)
        return norm["base_url"] or "", norm["accounts"]

    path = accounts_path_for(base_url, output_root)
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    # File template CHƯA điền (có '_huong_dan') -> coi như rỗng để không nuốt placeholder.
    is_template = isinstance(existing, dict) and "_huong_dan" in existing
    real_existing = {} if is_template else existing

    if add_accounts:                                   # khai báo thêm -> merge + chuẩn hoá + ghi
        merged = acc.merge_accounts(real_existing, add_accounts, base_url)
        _write_accounts(path, merged)
        print("Accounts   :", str(path), "(+%d khai báo, tổng %d role)"
              % (len(add_accounts), len(merged["accounts"])))
        return merged["base_url"] or "", merged["accounts"]

    if real_existing.get("accounts"):                  # đã điền -> chuẩn hoá (tự sửa định dạng lỏng)
        norm = acc.normalize_accounts(real_existing["accounts"],
                                      base_url or real_existing.get("base_url"))
        if norm["accounts"] != real_existing["accounts"]:   # file lỏng -> ghi lại bản chuẩn
            _write_accounts(path, norm)
        print("Accounts   :", str(path), "(%d role)" % len(norm["accounts"]))
        return norm["base_url"] or "", norm["accounts"]

    # Chưa có account cho target này (hoặc mới chỉ có template) -> yêu cầu điền/khai báo.
    _write_accounts(path, accounts_template(base_url))
    print("NEED_ACCOUNTS:", str(path))
    print("Chưa có account cho target này. Đã tạo template ở đường dẫn trên.")
    print("-> Cách 1: mở file điền role/username + mật khẩu. Mật khẩu: 'secret' (thẳng")
    print("   trong file — file trong runs/ đã gitignore) HOẶC 'secret_env' (tên biến env).")
    print("-> Cách 2: khai báo nhanh (mật khẩu đi thẳng vào file), vd:")
    print("     python .claude/skills/apidiscovery/setup.py --url %s \\" % (base_url or "<URL>"))
    print("        --add-account \"admin:admin@site.com:matkhau\" --add-account \"user:u@site.com:pw\"")
    print("   (tự chuẩn hoá; bỏ phần mật khẩu -> dùng env <ROLE>_PW).")
    raise SystemExit(2)


def _parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="apidiscovery",
        description="Black-box API discovery agent — crawl 1 URL với account/role cho trước.",
    )
    p.add_argument("--url", help="base URL mục tiêu (ghi đè base_url trong file accounts)")
    p.add_argument("--accounts",
                   help="(tùy chọn) file accounts tường minh. Bỏ trống -> dùng "
                        "runs/<slug>/accounts.json (cô lập theo target).")
    p.add_argument("--output-root", default="runs", help="thư mục gốc output (mặc định: runs)")
    p.add_argument("--add-account", action="append", metavar="ROLE:USER[:SECRET]", default=[],
                   help="Khai báo thêm 1 account (lặp nhiều lần). Kiểu lỏng được chuẩn hoá: "
                        "'admin:a@x.com:pw' hoặc 'manager=m@x.com'. Bỏ secret -> dùng env <ROLE>_PW.")
    return p.parse_args(argv)


async def _run(config: RunConfig) -> str:
    """Setup + ghi manifest. Trả đường dẫn run_dir."""
    ctx = await Orchestrator(config).setup()
    run_dir = str(ctx.workspace.run_dir)
    ctx.workspace.write_json("run_manifest.json", run_manifest(config, run_dir))
    return run_dir


def main(argv=None) -> None:
    # Console Windows mặc định cp1252 không in được tiếng Việt -> ép UTF-8.
    import sys
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    args = _parse_args(argv)
    # Cần base_url TRƯỚC để định vị accounts theo target (runs/<slug>/accounts.json).
    base_url = args.url
    if not base_url and args.accounts:
        base_url, _ = load_accounts_file(args.accounts)
    if not base_url:
        raise SystemExit("Thiếu base_url: truyền --url (hoặc --accounts có base_url).")

    try:
        file_url, accounts = ensure_accounts(base_url, args.accounts, args.output_root,
                                             add_accounts=args.add_account)
    except ValueError as e:                       # khai báo account sai định dạng -> báo rõ
        raise SystemExit("Account không hợp lệ: %s" % e)
    base_url = base_url or file_url
    if not accounts:
        raise SystemExit("File accounts rỗng — thêm ít nhất 1 role vào 'accounts'.")
    config = build_config(base_url, accounts, output_root=args.output_root)

    run_dir = asyncio.run(_run(config))
    print("Target     :", base_url)
    print("Roles      :", ", ".join(a.role.name for a in config.accounts) or "(none)")
    print("Run folder :", run_dir)
    print("Manifest   :", str(Path(run_dir) / "run_manifest.json"))
    print("Status     : workspace + accounts đã sẵn sàng.")
    print("             Discovery do AI điều phối — chạy skill `apidiscovery` với RUN_DIR này.")


if __name__ == "__main__":  # pragma: no cover
    main()
