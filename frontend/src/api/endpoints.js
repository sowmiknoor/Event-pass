// One function per backend endpoint, grouped by domain. Pages import from here
// so URL changes happen in one place.
import { api } from "./client.js";

const qs = (params) => {
  const p = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return p.length ? `?${new URLSearchParams(p)}` : "";
};

export const authApi = {
  me: () => api("/api/auth/me"),
  login: (email, password) => api("/api/auth/login", { method: "POST", body: { email, password } }),
  register: (body) => api("/api/auth/register", { method: "POST", body }),
  registerOrganizer: (body) => api("/api/auth/register/organizer", { method: "POST", body }),
  requestVerification: () => api("/api/auth/verify-email/request", { method: "POST" }),
  verifyEmail: (token) => api("/api/auth/verify-email", { method: "POST", body: { token } }),
};

// Feature 1 - Interest-Based Recommender
export const interestsApi = {
  all: (search) => api(`/api/interests${qs({ search })}`),
  mine: (id) => api(`/api/attendees/${id}/interests`),
  save: (id, interestIds) => api(`/api/attendees/${id}/interests`, { method: "PUT", body: { interest_ids: interestIds } }),
  add: (id, interestId) => api(`/api/attendees/${id}/interests`, { method: "POST", body: { interest_id: interestId } }),
  remove: (id, interestId) => api(`/api/attendees/${id}/interests/${interestId}`, { method: "DELETE" }),
  saveSkills: (id, skills) => api(`/api/attendees/${id}/skills`, { method: "PUT", body: { skills } }),
  interact: (id, sessionId, kind) =>
    api(`/api/attendees/${id}/interactions`, { method: "POST", body: { session_id: sessionId, kind } }),
  recommendations: (id, params) => api(`/api/attendees/${id}/recommendations${qs(params)}`),
  discover: (section, limit = 3) => api(`/api/sessions/discover${qs({ section, limit })}`),
};

// Public catalog of approved events (attendee "Browse events")
export const eventsApi = {
  list: () => api("/api/events"),
  get: (id) => api(`/api/events/${id}`),
  sessions: (id) => api(`/api/events/${id}/sessions`),
  announcements: (id) => api(`/api/events/${id}/announcements`),
};

export const sessionsApi = {
  get: (sessionId) => api(`/api/sessions/${sessionId}`),
  register: (sessionId) => api(`/api/sessions/${sessionId}/registrations`, { method: "POST" }),
  unregister: (sessionId) => api(`/api/sessions/${sessionId}/registrations`, { method: "DELETE" }),
  mine: (attendeeId) => api(`/api/attendees/${attendeeId}/registrations`),
};

// Feature 2 - Conflict-Free Smart Schedule Builder
export const scheduleApi = {
  view: (id, gap = 0) => api(`/api/attendees/${id}/schedule${qs({ min_gap_minutes: gap || undefined })}`),
  add: (id, sessionId) => api(`/api/attendees/${id}/schedule`, { method: "POST", body: { session_id: sessionId } }),
  remove: (id, sessionId) => api(`/api/attendees/${id}/schedule/${sessionId}`, { method: "DELETE" }),
  setPriority: (id, sessionId, priority) =>
    api(`/api/attendees/${id}/schedule/${sessionId}`, { method: "PATCH", body: { priority } }),
  optimize: (id, gap = 0) =>
    api(`/api/attendees/${id}/schedule/optimize`, { method: "POST", body: { min_gap_minutes: Number(gap) } }),
  suggestions: (id, gap = 0, limit = 3) =>
    api(`/api/attendees/${id}/schedule/suggestions${qs({ min_gap_minutes: gap || undefined, limit })}`),
};

// Feature 3 - Networking Matcher
export const networkingApi = {
  profile: (id) => api(`/api/attendees/${id}/networking/profile`),
  saveProfile: (id, body) => api(`/api/attendees/${id}/networking/profile`, { method: "PUT", body }),
  matches: (id) => api(`/api/attendees/${id}/networking/matches`),
  icebreaker: (id, otherId) => api(`/api/attendees/${id}/networking/matches/${otherId}/icebreaker`),
  connections: (id) => api(`/api/attendees/${id}/connections`),
  connect: (id, addresseeId, message) =>
    api(`/api/attendees/${id}/connections`, { method: "POST", body: { addressee_id: addresseeId, message } }),
  accept: (id, connId) => api(`/api/attendees/${id}/connections/${connId}/accept`, { method: "POST" }),
  decline: (id, connId) => api(`/api/attendees/${id}/connections/${connId}/decline`, { method: "POST" }),
  remove: (id, connId) => api(`/api/attendees/${id}/connections/${connId}`, { method: "DELETE" }),
};

// Feature 4 - Dynamic Event Experience Personalization
export const dashboardApi = {
  get: (id) => api(`/api/attendees/${id}/dashboard`),
  preferences: (id) => api(`/api/attendees/${id}/notification-preferences`),
  savePreferences: (id, body) => api(`/api/attendees/${id}/notification-preferences`, { method: "PUT", body }),
};

export const notificationsApi = {
  list: () => api("/api/notifications"),
  read: (id) => api(`/api/notifications/${id}/read`, { method: "POST" }),
};

export const organizerApi = {
  events: () => api("/api/organizer/events"),
  calendar: () => api("/api/organizer/calendar"),
  availability: (id, date) => api(`/api/organizer/events/${id}/availability${qs({ date })}`),
  createEvent: (body) => api("/api/organizer/events", { method: "POST", body }),
  event: (id) => api(`/api/organizer/events/${id}`),
  updateEvent: (id, body) => api(`/api/organizer/events/${id}`, { method: "PATCH", body }),
  submit: (id) => api(`/api/organizer/events/${id}/submit`, { method: "POST" }),
  unpublish: (id) => api(`/api/organizer/events/${id}/unpublish`, { method: "POST" }),
  rooms: (id) => api(`/api/organizer/events/${id}/rooms`),
  createRoom: (id, body) => api(`/api/organizer/events/${id}/rooms`, { method: "POST", body }),
  sessions: (id) => api(`/api/organizer/events/${id}/sessions`),
  createSession: (id, body) => api(`/api/organizer/events/${id}/sessions`, { method: "POST", body }),
  updateSession: (sessionId, body) => api(`/api/organizer/sessions/${sessionId}`, { method: "PATCH", body }),
  reinstateSession: (sessionId) => api(`/api/organizer/sessions/${sessionId}/reinstate`, { method: "POST" }),
  cancelSession: (sessionId) => api(`/api/organizer/sessions/${sessionId}/cancel`, { method: "POST" }),
  staff: (id) => api(`/api/organizer/events/${id}/staff`),
  createStaff: (id, body) => api(`/api/organizer/events/${id}/staff`, { method: "POST", body }),
  removeStaff: (id, userId) => api(`/api/organizer/events/${id}/staff/${userId}`, { method: "DELETE" }),
  announcements: (id) => api(`/api/organizer/events/${id}/announcements`),
  announce: (id, body) => api(`/api/organizer/events/${id}/announcements`, { method: "POST", body }),
  deleteAnnouncement: (id, aid) => api(`/api/organizer/events/${id}/announcements/${aid}`, { method: "DELETE" }),
};

export const staffApi = {
  assignments: () => api("/api/staff/assignments"),
};

export const adminApi = {
  overview: () => api("/api/admin/overview"),
  organizers: (status) => api(`/api/admin/organizers${qs({ status })}`),
  approve: (userId, note) => api(`/api/admin/organizers/${userId}/approve`, { method: "POST", body: { note } }),
  reject: (userId, note) => api(`/api/admin/organizers/${userId}/reject`, { method: "POST", body: { note } }),
  users: (params) => api(`/api/admin/users${qs(params)}`),
  updateUser: (userId, body) => api(`/api/admin/users/${userId}`, { method: "PATCH", body }),
  permissions: () => api("/api/admin/permissions"),
  setPermissions: (role, permissions) => api(`/api/admin/permissions/${role}`, { method: "PUT", body: { permissions } }),
  events: (status, phase) => api(`/api/admin/events${qs({ status, phase })}`),
  eventAttendees: (id) => api(`/api/admin/events/${id}/attendees`),
  sessions: (params = {}) => api(`/api/admin/sessions${qs(params)}`),
  sessionAttendees: (id) => api(`/api/admin/sessions/${id}/attendees`),
  cancelEvent: (id, reason) => api(`/api/admin/events/${id}/cancel`, { method: "POST", body: { reason } }),
  revokeEvent: (id, reason) => api(`/api/admin/events/${id}/revoke`, { method: "POST", body: { reason } }),
  approveEvent: (id, note) => api(`/api/admin/events/${id}/approve`, { method: "POST", body: { note } }),
  rejectEvent: (id, reason) => api(`/api/admin/events/${id}/reject`, { method: "POST", body: { reason } }),
  removeEvent: (id, reason) => api(`/api/admin/events/${id}/remove`, { method: "POST", body: { reason } }),
  restoreEvent: (id) => api(`/api/admin/events/${id}/restore`, { method: "POST" }),
  auditLogs: (action) => api(`/api/admin/audit-logs${qs({ action })}`),
};
