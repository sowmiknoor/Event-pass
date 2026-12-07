// Module 1 - Intelligent Event Experience Engine (Features 1-4). Owned by Member 1.
import Dashboard from "../pages/attendee/Dashboard.jsx";
import Discover from "../pages/attendee/Discover.jsx";
import EventPage from "../pages/attendee/EventPage.jsx";
import MySchedule from "../pages/attendee/MySchedule.jsx";
import Networking from "../pages/attendee/Networking.jsx";

const attendee = ["attendee"];

export default [
  { path: "dashboard", element: <Dashboard />, roles: attendee, nav: { label: "Home", order: 10 } },          // F4
  { path: "discover", element: <Discover />, roles: attendee, nav: { label: "Discover", order: 20 } },        // F1
  { path: "schedule", element: <MySchedule />, roles: attendee, nav: { label: "My Schedule", order: 30 } },   // F2
  { path: "networking", element: <Networking />, roles: attendee, nav: { label: "Networking", order: 40 } },  // F3
  { path: "events/:eventId", element: <EventPage />, roles: attendee },
];
