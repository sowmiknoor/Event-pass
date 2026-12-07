// Module 2 - Smart Crowd & Venue Navigation (Features 5-8). Owned by Member 2.
// Replace the placeholder with the real pages; organizer pages go under "organizer/...",
// gate staff pages under "staff/...". Use nav order 50-79.
import ComingSoon from "../pages/ComingSoon.jsx";

export default [
  { path: "venue-map", roles: ["attendee"], nav: { label: "Venue Map", order: 60 },
    element: <ComingSoon title="Venue Map" feature="Feature 7"
      description="Find the shortest route between rooms on the venue map." /> },
];
