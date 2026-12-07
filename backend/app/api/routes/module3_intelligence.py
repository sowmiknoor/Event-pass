"""Module 3 - Event Intelligence & Organizer Decision Support.

   9. Event Attendance Forecasting Engine      -> /api/organizer/sessions/{id}/forecast
  10. Event Disruption & Recovery Planner      -> /api/organizer/sessions/{id}/disruptions
  11. Organizer Resource Allocation Optimizer  -> /api/organizer/events/{id}/allocations
  12. Event Performance Intelligence Engine    -> /api/organizer/events/{id}/performance
"""
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["Module 3 - Event Intelligence"])
