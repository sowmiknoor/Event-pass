"""Module 2 - Smart Crowd & Venue Navigation.

  5. Predictive Session Occupancy & Congestion Risk -> /api/organizer/events/{id}/occupancy-risk
  6. Queue-Aware Entry Slot Allocator               -> /api/events/{id}/entry-slots
  7. Smart Venue Route Optimizer (Dijkstra)         -> /api/events/{id}/route
  8. Real-Time Capacity Violation Detector          -> /api/staff/check-ins
"""
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["Module 2 - Crowd & Venue"])
