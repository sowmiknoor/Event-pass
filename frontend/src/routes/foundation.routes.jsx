// Shared foundation pages (organizer, gate staff, administrator, tickets). Change with care:
// these are used by every workstream.
import AdminConsole from "../pages/admin/AdminConsole.jsx";
import ComingSoon from "../pages/ComingSoon.jsx";
import OrganizerEventDetail from "../pages/organizer/OrganizerEventDetail.jsx";
import OrganizerEvents from "../pages/organizer/OrganizerEvents.jsx";
import StaffAssignments from "../pages/staff/StaffAssignments.jsx";

export default [
  { path: "tickets", roles: ["attendee"], nav: { label: "Tickets", order: 80 },
    element: <ComingSoon title="Tickets" feature="Event & Ticket workflow"
      description="Buy tickets with SSLCommerz and get your QR e-ticket." /> },
  { path: "organizer", element: <OrganizerEvents />, roles: ["organizer"], nav: { label: "My Events", order: 10 } },
  { path: "organizer/events/:eventId", element: <OrganizerEventDetail />, roles: ["organizer"] },
  { path: "staff", element: <StaffAssignments />, roles: ["gate_staff"], nav: { label: "Assignments", order: 10 } },
  { path: "admin", element: <AdminConsole />, roles: ["admin"], nav: { label: "Admin Console", order: 10 } },
];
