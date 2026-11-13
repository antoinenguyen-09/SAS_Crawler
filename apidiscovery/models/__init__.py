"""Data contracts dùng chung cho toàn hệ thống (pydantic v2).

Mọi skill/engine trao đổi qua các model trong package này. Artifact trung tâm
là ObservationTable (models.observation); mọi output đề bài (vd ma trận
Reachability×Identity) chỉ là một *view/projection* của bảng này.
"""

from apidiscovery.models.endpoint import (
    Channel,
    ConfidenceTier,
    Endpoint,
    EndpointTemplate,
    Method,
)
from apidiscovery.models.observation import (
    ObservationRow,
    ObservationTable,
    Outcome,
    ParamClass,
)
from apidiscovery.models.state import (
    EntityType,
    StateNode,
    StateTransition,
    StateTransitionGraph,
    SubjectRecord,
    Zone,
)
from apidiscovery.models.identity import Actor, Credential, Role, Session
from apidiscovery.models.discovery import (
    Candidate,
    RecallEstimate,
    SaturationMetrics,
)
from apidiscovery.models.report import Finding, ReachabilityMatrix, Report

__all__ = [
    # endpoint
    "Channel",
    "ConfidenceTier",
    "Endpoint",
    "EndpointTemplate",
    "Method",
    # observation
    "ObservationRow",
    "ObservationTable",
    "Outcome",
    "ParamClass",
    # state
    "EntityType",
    "StateNode",
    "StateTransition",
    "StateTransitionGraph",
    "SubjectRecord",
    "Zone",
    # identity
    "Actor",
    "Credential",
    "Role",
    "Session",
    # discovery
    "Candidate",
    "RecallEstimate",
    "SaturationMetrics",
    # report
    "Finding",
    "ReachabilityMatrix",
    "Report",
]
