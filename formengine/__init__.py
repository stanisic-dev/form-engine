"""form-engine: league tables, a form score, rule-based picks and a self-learning segment filter."""

from .data import LEAGUES, SEASONS, Match, load, load_fixtures, read_csv
from .form import Classification, ClassRules, FormTracker, ScoreRules, Status, classify
from .learner import FEATURES, SegmentFilter
from .picks import Pick, PickRules, candidate, double_chance_price, ticket
from .stats import Summary, summarize, wilson
from .table import Record, Table, TeamRow
from .walkforward import Decision, Engine, by_month

__all__ = [
    "LEAGUES",
    "SEASONS",
    "Match",
    "load",
    "load_fixtures",
    "read_csv",
    "Classification",
    "ClassRules",
    "FormTracker",
    "ScoreRules",
    "Status",
    "classify",
    "FEATURES",
    "SegmentFilter",
    "Pick",
    "PickRules",
    "candidate",
    "double_chance_price",
    "ticket",
    "Summary",
    "summarize",
    "wilson",
    "Record",
    "Table",
    "TeamRow",
    "Decision",
    "Engine",
    "by_month",
]
__version__ = "0.1.0"
