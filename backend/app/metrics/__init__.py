"""指标纯函数单一计算源包（严禁任何 IO 或数据库依赖）。"""

from app.metrics.quadrant import (
    calculate_hhi,
    classify_question_quadrant,
    validate_question_set_design,
)
from app.metrics.sampling import (
    calculate_mde,
    evaluate_answer_validity,
    evaluate_channel_health,
)
from app.metrics.visibility import (
    aggregate_source_battlemap,
    compute_api_app_consistency,
    compute_did_with_bootstrap,
    compute_emr_rates,
    compute_visibility_metrics,
    question_bootstrap_ci,
    wilson_confidence_interval,
)

__all__ = [
    "aggregate_source_battlemap",
    "calculate_hhi",
    "calculate_mde",
    "classify_question_quadrant",
    "compute_api_app_consistency",
    "compute_did_with_bootstrap",
    "compute_emr_rates",
    "compute_visibility_metrics",
    "evaluate_answer_validity",
    "evaluate_channel_health",
    "question_bootstrap_ci",
    "validate_question_set_design",
    "wilson_confidence_interval",
]
