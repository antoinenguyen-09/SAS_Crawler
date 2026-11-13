"""Cô lập giữa các lần chạy: mỗi RunContext.create() là state độc lập + run_dir riêng.

Đây là ràng buộc có kiểm chứng cho câu hỏi 'chạy target A rồi target B có dính nhau
không' — câu trả lời phải là KHÔNG.
"""

from datetime import datetime

from apidiscovery.config import RunConfig
from apidiscovery.engine.orchestrator import Orchestrator
from apidiscovery.models.observation import ObservationRow, Outcome
from apidiscovery.types import RunContext

DT = datetime(2026, 11, 12, 9, 0, 0)
DT2 = datetime(2026, 11, 12, 10, 0, 0)


def _row():
    return ObservationRow(
        endpoint_template_key=("h", "GET", "/x"), actor_role="admin", outcome=Outcome.OK_2XX
    )


def test_create_makes_fresh_empty_state(tmp_path):
    cfg = RunConfig(base_url="https://a.com", output_root=str(tmp_path))
    ctx = RunContext.create(cfg, now=DT)
    assert ctx.table.rows == []
    assert ctx.endpoints == {}
    assert ctx.workspace is not None
    assert ctx.workspace.run_dir.is_dir()


def test_two_runs_do_not_share_state(tmp_path):
    cfg = RunConfig(base_url="https://a.com", output_root=str(tmp_path))
    ctx1 = RunContext.create(cfg, now=DT)
    ctx1.table.add(_row())
    ctx1.endpoints[("h", "GET", "/x")] = object()

    ctx2 = RunContext.create(cfg, now=DT2)
    # Lần chạy 2 bắt đầu sạch, không thấy dữ liệu của lần 1.
    assert ctx2.table.rows == []
    assert ctx2.endpoints == {}
    # Hai lần chạy ghi vào hai run_dir khác nhau (cùng target_dir).
    assert ctx1.workspace.run_dir != ctx2.workspace.run_dir
    assert ctx1.workspace.target_dir == ctx2.workspace.target_dir


def test_different_targets_have_different_workspaces(tmp_path):
    a = RunContext.create(RunConfig(base_url="https://a.com", output_root=str(tmp_path)), now=DT)
    b = RunContext.create(RunConfig(base_url="https://b.com", output_root=str(tmp_path)), now=DT)
    assert a.workspace.target_dir != b.workspace.target_dir


async def test_orchestrator_setup_builds_isolated_ctx(tmp_path):
    cfg = RunConfig(base_url="https://a.com", output_root=str(tmp_path))
    ctx = await Orchestrator(cfg).setup()
    assert ctx.table.rows == []
    assert ctx.workspace.run_dir.is_dir()
