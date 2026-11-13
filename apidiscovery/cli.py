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
        "status": "setup_only: discovery pipeline chưa được implement (skeleton)",
    }


def load_accounts_file(path: str) -> tuple[str, list[dict]]:
    """Đọc file JSON {base_url, accounts:[...]}. Trả (base_url, accounts)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("base_url", ""), data.get("accounts", [])


def _parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="apidiscovery",
        description="Black-box API discovery agent — crawl 1 URL với account/role cho trước.",
    )
    p.add_argument("--url", help="base URL mục tiêu (ghi đè base_url trong file accounts)")
    p.add_argument("--accounts", required=True,
                   help="file JSON {base_url, accounts:[{role,username,secret_env|secret}]}")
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
    file_url, accounts = load_accounts_file(args.accounts)
    base_url = args.url or file_url
    if not base_url:
        raise SystemExit("Thiếu base_url: truyền --url hoặc đặt trong file accounts.")
    config = build_config(base_url, accounts, output_root=args.output_root)

    run_dir = asyncio.run(_run(config))
    print("Target     :", base_url)
    print("Roles      :", ", ".join(a.role.name for a in config.accounts) or "(none)")
    print("Run folder :", run_dir)
    print("Manifest   :", str(Path(run_dir) / "run_manifest.json"))
    print("Status     : workspace + accounts đã sẵn sàng.")
    print("             Vòng lặp discovery chưa được implement (skeleton) — xem README.")


if __name__ == "__main__":  # pragma: no cover
    main()
