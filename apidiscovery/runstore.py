"""RunStore — state chia sẻ của một lần chạy, lưu JSON trong run_dir.

Mỗi tool-script (recon/login/crawl/probe/seed/report) là một tiến trình riêng,
nên state KHÔNG ở RAM mà trên đĩa, dưới run_dir:

    run_dir/
      endpoints.json          # list[Endpoint] đã phát hiện
      observations.json       # ObservationTable (artifact trung tâm §6.2)
      candidates.json         # list[Candidate] (harvest/LLM-guess)
      sessions/<role>.json    # session đã login của mỗi role (token/cookies/storage)
      stg/<entity>.json       # StateTransitionGraph đã học
      report.json             # Report cuối

Orchestrator (Claude) và các script cùng đọc/ghi qua lớp này.
"""

from __future__ import annotations

import json
from pathlib import Path

from apidiscovery.models.endpoint import Endpoint
from apidiscovery.models.observation import ObservationRow, ObservationTable


class RunStore:
    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)

    # ---- paths ----
    @property
    def _endpoints(self) -> Path:
        return self.run_dir / "endpoints.json"

    @property
    def _observations(self) -> Path:
        return self.run_dir / "observations.json"

    @property
    def _sessions_dir(self) -> Path:
        d = self.run_dir / "sessions"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ---- endpoints ----
    def save_endpoints(self, endpoints: list[Endpoint]) -> None:
        from apidiscovery.naming import endpoint_name
        for e in endpoints:                       # tên người-đọc (ui_path hoặc suy từ path)
            e.name = endpoint_name(e.method.value, e.url, e.ui_path)
        data = [e.model_dump(mode="json") for e in endpoints]
        self._endpoints.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def load_endpoints(self) -> list[Endpoint]:
        if not self._endpoints.exists():
            return []
        data = json.loads(self._endpoints.read_text(encoding="utf-8"))
        return [Endpoint.model_validate(d) for d in data]

    # ---- observation table ----
    def save_table(self, table: ObservationTable) -> None:
        self._observations.write_text(
            table.model_dump_json(indent=2), encoding="utf-8"
        )

    def load_table(self) -> ObservationTable:
        if not self._observations.exists():
            return ObservationTable()
        return ObservationTable.model_validate_json(
            self._observations.read_text(encoding="utf-8")
        )

    def append_observation(self, row: ObservationRow) -> None:
        table = self.load_table()
        table.add(row)
        self.save_table(table)

    # ---- sessions (per role) ----
    def save_session(self, role: str, session: dict) -> None:
        path = self._sessions_dir / ("%s.json" % role)
        path.write_text(
            json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def load_session(self, role: str) -> dict | None:
        path = self._sessions_dir / ("%s.json" % role)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
