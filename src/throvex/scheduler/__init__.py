"""Scheduling policies. Status: fcfs, priority and sjf-estimate implemented."""

from throvex.scheduler.fcfs import FcfsPolicy
from throvex.scheduler.priority import PriorityPolicy
from throvex.scheduler.sjf import SjfEstimatePolicy

__all__ = ["FcfsPolicy", "PriorityPolicy", "SjfEstimatePolicy"]
