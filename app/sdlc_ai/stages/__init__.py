"""Single-responsibility stage handlers used by the orchestrator."""

from .analysis import analyze
from .build import build
from .design import design
from .deploy import deploy
from .docs import document
from .evaluate import evaluate
from .implement import implement
from .plan import plan
from .review import review
from .testing import test

HANDLERS = {
    "ANALYZE": analyze,
    "PLAN": plan,
    "DESIGN": design,
    "IMPLEMENT": implement,
    "REVIEW": review,
    "TEST": test,
    "BUILD": build,
    "DEPLOY": deploy,
    "DOCS": document,
    "EVALUATE": evaluate,
}
