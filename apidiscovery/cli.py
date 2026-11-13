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
        "_huong_dan": "Điền account thật của các role rồi chạy lại /apidiscovery. "
                      "Mật khẩu đặt qua biến môi trường (secret_env = TÊN biến), "
                      "KHÔNG ghi mật khẩu trực tiếp vào đây. File này nằm trong "
                      "runs/ (đã gitignore) nên không bao giờ lên git.",
        "base_url": base_url,
        "accounts": [
            {"role": "admin", "rank": 3, "username": "admin@example.com", "secret_env": "ADMIN_PW"},
            {"role": "user", "rank": 1, "username": "user@example.com", "secret_env": "USER_PW"},
        ],
    }


def ensure_accounts(base_url: str, accounts_arg: str | None, output_root: str) -> tuple[str, list[dict]]:
    """Định vị accounts THEO TARGET; nếu chưa có -> tạo template & yêu cầu điền.

    Thứ tự tìm:
      1) --accounts <file> nếu truyền tường minh.
      2) runs/<slug>/accounts.json  (vị trí chuẩn: cô lập theo target, trong gitignore).
    Nếu không thấy -> ghi template vào (2), in 'NEED_ACCOUNTS: <path>' rồi exit(2)
    để skill/AI HỎI người dùng điền account trước khi crawl.
    """
    from apidiscovery.workspace import accounts_path_for

    if accounts_arg:
        return load_accounts_file(accounts_arg)

    path = accounts_path_for(base_url, output_root)
    if path.exists():
        _, accounts = load_accounts_file(str(path))
        print("Accounts   :", str(path), "(%d role)" % len(accounts))
        return "", accounts

    # Chưa có account cho target này -> tạo template, yêu cầu người dùng điền.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(accounts_template(base_url), ensure_ascii=False, indent=2),
                    encoding="utf-8")
    print("NEED_ACCOUNTS:", str(path))
    print("Chưa có account cho target này. Đã tạo template ở đường dẫn trên.")
    print("-> Mở file, điền role/username thật (mật khẩu qua biến môi trường secret_env),")
    print("   rồi chạy lại /apidiscovery cùng URL. (File nằm trong runs/ -> không lên git.)")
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

    file_url, accounts = ensure_accounts(base_url, args.accounts, args.output_root)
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
