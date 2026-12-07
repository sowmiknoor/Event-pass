"""Fill the development database with realistic activity - created through the real API.

    python populate.py               # everything below
    python populate.py --networking  # only the networking step (for a database populated earlier)

Adds, on top of whatever is already there:
  * 10 organizations: each signs up as an organizer, verifies its email and is approved
    by the administrator (admin@eventpass.dev);
  * 2 events per organization (20): venue, 3 rooms, 5 interest-tagged sessions and a gate
    staff member each, submitted by the organizer and approved by the administrator;
  * 200 attendees: each signs up, verifies its email, picks interests (and sometimes
    skills), browses its Feature 1 recommendations and registers for sessions. Seat limits
    are enforced and nobody registers for two sessions at the same time;
  * networking: about 45% of those attendees opt in with a headline, a bio written from
    their own interests, skills and goals; some send connection requests to their best
    live matches, which the other person accepts, declines or leaves pending.

Nothing is written to the database directly: every row goes through the same endpoints,
validation, audit log entries and notifications as a click in the app, so every event has
a real organizer record and a real administrator approval. The data is fictional and
reproducible (fixed random seed). Refuses to run in production or twice on one database.

Needs the admin account from seed.py (admin@eventpass.dev / password123), or set
EVENTPASS_ADMIN_EMAIL / EVENTPASS_ADMIN_PASSWORD.
"""
import logging
import os
import random
import sys
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

TZ = ZoneInfo("Asia/Dhaka")
PASSWORD = "password123"
RNG = random.Random(2026)
ATTENDEES = 200
ORG_DOMAIN = "org.eventpass.dev"
ATTENDEE_DOMAIN = "attendee.eventpass.dev"

# Interest names must match the catalog created by seed.py.
AI, ML, ROB, DS, SEC, CLOUD, WEB, IOT = ("Artificial Intelligence", "Machine Learning", "Robotics", "Data Science",
                                         "Cybersecurity", "Cloud & DevOps", "Web Development", "IoT")
NEURO, MEDIMG, BIO, HEALTH = "Neuroscience", "Medical Imaging", "Bioinformatics", "Healthcare"
RES, ENT, HACK, UX, CAREER = "Research", "Entrepreneurship", "Hackathons", "UI/UX Design", "Careers"
GROUP = {**dict.fromkeys([AI, ML, ROB, DS, SEC, CLOUD, WEB, IOT], "Technology"),
         **dict.fromkeys([NEURO, MEDIMG, BIO, HEALTH], "Science & Health"),
         **dict.fromkeys([RES, ENT, HACK, UX, CAREER], "Career & Community")}

# organization, contact person, city, description, [(event title, category, days, description,
#   [(session title, type, [tags])] x5)] x2
ORGANIZATIONS = [
    ("Dhaka AI Society", "Farhan Kabir", "Dhaka", "Community of AI researchers and engineers in Dhaka.", [
        ("Applied AI Summit 2026", "conference", 2, "Two days of talks on putting AI to work in industry.", [
            ("Keynote: The State of Applied AI", "Keynote", [AI, ML, RES]),
            ("LLMs in Production", "Talk", [AI, ML, CLOUD]),
            ("Computer Vision for Agriculture", "Talk", [AI, ML, DS]),
            ("Responsible AI Panel", "Talk", [AI, RES, CAREER]),
            ("Prompt Engineering Lab", "Workshop", [AI, ML])]),
        ("Deep Learning Bootcamp", "workshop", 1, "Hands-on day building neural networks from scratch.", [
            ("Neural Networks from First Principles", "Workshop", [ML, AI]),
            ("Training on a Budget: GPUs and Tricks", "Talk", [ML, CLOUD]),
            ("Transformers Explained", "Talk", [AI, ML, RES]),
            ("Kaggle Mini-Challenge", "Competition", [ML, DS, HACK]),
            ("Model Deployment with FastAPI", "Workshop", [ML, WEB, CLOUD])])]),
    ("Bengal Robotics Club", "Nusrat Hossain", "Chattogram", "Student robotics club building autonomous robots.", [
        ("RoboWars Chattogram", "festival", 2, "Robot competitions, showcases and build sessions.", [
            ("Opening: Robots of Bengal", "Ceremony", [ROB, CAREER]),
            ("Line Follower Championship", "Competition", [ROB, IOT, HACK]),
            ("Sumo Bot Battle", "Competition", [ROB, HACK]),
            ("ROS 2 for Beginners", "Workshop", [ROB, ML]),
            ("Campus Bots Showcase", "Showcase", [ROB, AI, IOT])]),
        ("Embedded Systems & IoT Day", "workshop", 1, "Microcontrollers, sensors and connected devices.", [
            ("Arduino to ESP32: Getting Started", "Workshop", [IOT, ROB]),
            ("Sensor Networks for Smart Farming", "Talk", [IOT, DS]),
            ("Securing IoT Devices", "Talk", [IOT, SEC]),
            ("Edge AI on Microcontrollers", "Talk", [IOT, AI, ML]),
            ("Build a Smart Home Hub", "Workshop", [IOT, WEB])])]),
    ("NeuroHealth Research Network", "Dr. Tahmina Akter", "Dhaka", "Researchers in neuroscience and medical AI.", [
        ("Medical Imaging Symposium", "conference", 2, "Advances in imaging, diagnosis and clinical AI.", [
            ("Keynote: AI in Radiology", "Keynote", [MEDIMG, AI, HEALTH]),
            ("MRI Segmentation Techniques", "Talk", [MEDIMG, ML, RES]),
            ("Image Segmentation Challenge", "Competition", [MEDIMG, ML, HACK]),
            ("Brain-Computer Interfaces", "Talk", [NEURO, AI, RES]),
            ("Ethics of Clinical AI", "Talk", [HEALTH, AI, RES])]),
        ("Healthcare Data Science Forum", "conference", 1, "Using data to improve patient care.", [
            ("Electronic Health Records Analytics", "Talk", [HEALTH, DS]),
            ("Predicting Disease Outbreaks", "Talk", [HEALTH, DS, ML]),
            ("Computational Neuroscience Lab", "Workshop", [NEURO, DS, RES]),
            ("Wearables and Patient Monitoring", "Talk", [HEALTH, IOT]),
            ("Research Poster Showcase", "Showcase", [RES, HEALTH])])]),
    ("CyberShield Bangladesh", "Imran Chowdhury", "Dhaka", "Security professionals sharing defensive practice.", [
        ("Cyber Defense Conference", "conference", 2, "Threats, defenses and incident response.", [
            ("Keynote: The Threat Landscape in South Asia", "Keynote", [SEC, CAREER]),
            ("Incident Response Playbooks", "Talk", [SEC, CLOUD]),
            ("Securing Hospital Networks", "Talk", [SEC, HEALTH, IOT]),
            ("Web Application Security Lab", "Workshop", [SEC, WEB]),
            ("Careers in Cybersecurity Panel", "Talk", [SEC, CAREER])]),
        ("Capture the Flag Night", "hackathon", 1, "Team CTF for students and professionals.", [
            ("CTF Briefing", "Talk", [SEC, HACK]),
            ("Capture the Flag: Main Round", "Competition", [SEC, HACK]),
            ("Reverse Engineering 101", "Workshop", [SEC]),
            ("Cloud Misconfigurations", "Talk", [SEC, CLOUD]),
            ("CTF Awards & Write-ups", "Ceremony", [SEC, HACK, CAREER])])]),
    ("CloudNative Dhaka", "Rafiq Ahmed", "Dhaka", "Meetup group for cloud, containers and DevOps.", [
        ("Cloud & DevOps Days", "conference", 2, "Everything about shipping software to the cloud.", [
            ("Keynote: Platform Engineering", "Keynote", [CLOUD, CAREER]),
            ("CI/CD Pipelines that Scale", "Talk", [CLOUD, WEB]),
            ("Observability with OpenTelemetry", "Talk", [CLOUD]),
            ("Serverless Web Apps", "Workshop", [CLOUD, WEB]),
            ("MLOps on Kubernetes", "Talk", [CLOUD, ML])]),
        ("Kubernetes in Production Workshop", "workshop", 1, "A full day running real clusters.", [
            ("Kubernetes Fundamentals", "Workshop", [CLOUD]),
            ("Helm and GitOps", "Workshop", [CLOUD, WEB]),
            ("Securing Clusters", "Talk", [CLOUD, SEC]),
            ("Cost Control in the Cloud", "Talk", [CLOUD, ENT]),
            ("Troubleshooting Challenge", "Competition", [CLOUD, HACK])])]),
    ("Sylhet Startup Hub", "Sadia Rahman", "Sylhet", "Incubator helping founders in north-east Bangladesh.", [
        ("Startup Pitch Fest", "festival", 1, "Founders pitch to investors and mentors.", [
            ("Opening: Building in Bangladesh", "Ceremony", [ENT, CAREER]),
            ("From Idea to MVP", "Workshop", [ENT, WEB]),
            ("Startup Pitch Competition", "Competition", [ENT, CAREER]),
            ("Fundraising 101", "Talk", [ENT]),
            ("AI Startups Showcase", "Showcase", [ENT, AI])]),
        ("Founders & Careers Meetup", "meetup", 1, "Careers in startups and how to join one.", [
            ("Working at an Early-stage Startup", "Talk", [CAREER, ENT]),
            ("Product Management Basics", "Workshop", [CAREER, UX]),
            ("Resume and Portfolio Clinic", "Workshop", [CAREER]),
            ("Founder Stories Panel", "Talk", [ENT, CAREER]),
            ("Hiring Fair", "Showcase", [CAREER])])]),
    ("UX Collective Dhaka", "Maliha Islam", "Dhaka", "Designers and researchers improving digital products.", [
        ("Design Systems Conference", "conference", 1, "Building consistent, accessible interfaces.", [
            ("Keynote: Design at Scale", "Keynote", [UX, CAREER]),
            ("Accessible Components", "Talk", [UX, WEB]),
            ("Tokens and Theming", "Workshop", [UX, WEB]),
            ("Design Critique Showcase", "Showcase", [UX]),
            ("Designing AI Products", "Talk", [UX, AI])]),
        ("UX Research Sprint", "workshop", 1, "Interviewing users and testing prototypes in one day.", [
            ("User Interview Techniques", "Workshop", [UX, RES]),
            ("Usability Testing Live", "Workshop", [UX]),
            ("Analytics for Designers", "Talk", [UX, DS]),
            ("Design Sprint Challenge", "Competition", [UX, HACK]),
            ("UX Careers Panel", "Talk", [UX, CAREER])])]),
    ("Women in Tech BD", "Ayesha Siddiqua", "Dhaka", "Network supporting women in technology careers.", [
        ("Women in Tech Leadership Summit", "conference", 1, "Leadership, mentoring and careers in tech.", [
            ("Keynote: Leading Engineering Teams", "Keynote", [CAREER]),
            ("Mentorship Circles", "Workshop", [CAREER, RES]),
            ("Women Founders Panel", "Talk", [ENT, CAREER]),
            ("Negotiating Your Offer", "Workshop", [CAREER]),
            ("Women in Data Science", "Talk", [DS, CAREER])]),
        ("Code & Careers Day", "workshop", 1, "Coding workshops and career guidance for students.", [
            ("Your First Web App", "Workshop", [WEB, CAREER]),
            ("Intro to Python for Data", "Workshop", [DS, ML]),
            ("Mock Technical Interviews", "Workshop", [CAREER]),
            ("Mini Hackathon", "Competition", [HACK, WEB]),
            ("Alumni Career Talks", "Talk", [CAREER, RES])])]),
    ("Bangladesh Data Science Guild", "Dr. Kamrul Hasan", "Rajshahi", "Practitioners of data science and analytics.", [
        ("Data Science Conference", "conference", 2, "Talks and labs from data teams across the country.", [
            ("Keynote: Data for Development", "Keynote", [DS, RES]),
            ("Forecasting with Machine Learning", "Talk", [DS, ML]),
            ("Data Visualization Lab", "Workshop", [DS, UX]),
            ("Big Data on the Cloud", "Talk", [DS, CLOUD]),
            ("Datathon", "Competition", [DS, HACK])]),
        ("Bioinformatics & Genomics Workshop", "workshop", 1, "Computational biology for beginners.", [
            ("Bioinformatics with Python", "Workshop", [BIO, DS]),
            ("Genome Sequencing Explained", "Talk", [BIO, RES]),
            ("Protein Structure with AI", "Talk", [BIO, AI, ML]),
            ("Public Health Genomics", "Talk", [BIO, HEALTH]),
            ("Research Lightning Talks", "Showcase", [BIO, RES])])]),
    ("Campus Web Developers Guild", "Tanvir Alam", "Khulna", "Students building for the web together.", [
        ("Full-Stack Web Hackathon", "hackathon", 2, "24 hours to build a full-stack web app.", [
            ("Hackathon Kick-off", "Ceremony", [HACK, WEB]),
            ("24-Hour Build: Smart Campus", "Competition", [HACK, WEB, IOT]),
            ("React Crash Course", "Workshop", [WEB, UX]),
            ("APIs with FastAPI", "Workshop", [WEB, CLOUD]),
            ("Demo Day Showcase", "Showcase", [WEB, ENT])]),
        ("Web Performance Meetup", "meetup", 1, "Making websites fast and reliable.", [
            ("Core Web Vitals in Practice", "Talk", [WEB]),
            ("Caching Strategies", "Talk", [WEB, CLOUD]),
            ("Accessibility Audits", "Workshop", [WEB, UX]),
            ("Securing Web Apps", "Talk", [WEB, SEC]),
            ("Performance Challenge", "Competition", [WEB, HACK])])]),
]

VENUES = {
    "Dhaka": [("Bashundhara Convention Hall", "Bashundhara R/A, Dhaka"), ("Gulshan Tech Center", "Gulshan 1, Dhaka"),
              ("Dhanmondi Innovation Hub", "Dhanmondi 27, Dhaka")],
    "Chattogram": [("Agrabad Expo Center", "Agrabad, Chattogram")],
    "Sylhet": [("Sylhet Hi-Tech Park", "Companiganj, Sylhet")],
    "Rajshahi": [("Rajshahi Science Hall", "Motihar, Rajshahi")],
    "Khulna": [("Khulna Campus Arena", "Sonadanga, Khulna")],
}
ROOM_SETS = [(("Hall A", 150), ("Room 201", 60), ("Lab 3", 15)),       # small labs fill up
             (("Main Hall", 200), ("Seminar Room", 80), ("Studio", 15)),
             (("Auditorium", 120), ("Room B", 50), ("Workshop Lab", 12))]
DAY_SLOTS = [("10:00", "11:00"), ("11:30", "12:30"), ("14:00", "15:30")]

FIRST = ["Ahmed", "Anika", "Arif", "Ayesha", "Fahim", "Farhana", "Habib", "Imran", "Jannat", "Kamal", "Lamia",
         "Mahmud", "Mehnaz", "Mitu", "Nabil", "Nadia", "Nafis", "Nasrin", "Omar", "Priya", "Rafi", "Rahim",
         "Rakib", "Rifat", "Riya", "Sabbir", "Sadia", "Sakib", "Samia", "Shafin", "Shahed", "Sumaiya", "Tahsin",
         "Tania", "Tanvir", "Tasnim", "Zara", "Zubair", "Ishrat", "Mursalin"]
LAST = ["Ahmed", "Akter", "Alam", "Begum", "Chowdhury", "Das", "Haque", "Hasan", "Hossain", "Islam", "Kabir",
        "Karim", "Khan", "Mahmud", "Miah", "Rahman", "Roy", "Sarker", "Siddique", "Uddin"]
SPEAKERS = ["Dr. Arefin Haque", "Dr. Shirin Sultana", "Mahfuz Anam", "Rumana Ferdous", "Dr. Saiful Islam",
            "Tasneem Khalil", "Dr. Moinul Hoque", "Lubna Yasmin", "Kazi Rahat", "Dr. Nafisa Chowdhury",
            "Zahid Hasan", "Sharmin Akhter", "Dr. Rezaul Karim", "Fatema Tuz Zohra", "Asif Iqbal",
            "Dr. Monira Begum", "Tariq Aziz", "Nowshin Tabassum", "Dr. Habibur Rahman", "Shamima Nasrin",
            "Mushfiq Rahman", "Dr. Ruhul Amin", "Sabrina Huq", "Ehsan Kabir", "Dr. Jesmin Ara"]
SKILLS = ["Python", "JavaScript", "React", "SQL", "Docker", "Kubernetes", "PyTorch", "TensorFlow", "Figma",
          "Public speaking", "Data analysis", "C++", "Linux", "Arduino", "ROS"]
# Attendee personas: interest clusters people realistically pick together.
PERSONAS = [[AI, ML, DS, RES], [ROB, IOT, AI, HACK], [HEALTH, MEDIMG, NEURO, BIO, DS], [SEC, CLOUD, WEB],
            [ENT, CAREER, UX], [WEB, UX, HACK, CAREER], [DS, ML, CLOUD], [RES, BIO, NEURO, AI]]


class ApiError(RuntimeError):
    pass


def call(client: TestClient, method: str, url: str, token: str | None = None, *, ok=(200, 201, 204), **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = client.request(method, url, headers=headers, **kw)
    if r.status_code not in ok:
        raise ApiError(f"{method} {url} -> {r.status_code}: {r.text[:300]}")
    return r.json() if r.content else None


def phone() -> str:
    return "+8801" + RNG.choice("3456789") + "".join(RNG.choice("0123456789") for _ in range(8))


def slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-").replace("--", "-")


def sign_up(client: TestClient, url: str, body: dict) -> tuple[int, str]:
    """Register, then verify the email with the link the app sends."""
    res = call(client, "POST", url, json=body)
    token = parse_qs(urlparse(res["dev_verification_url"]).query)["token"][0]
    call(client, "POST", "/api/auth/verify-email", json={"token": token})
    return res["user"]["id"], res["access_token"]


def at(day1: datetime, day: int, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return (day1 + timedelta(days=day - 1)).replace(hour=h, minute=m)


def create_organizations(client: TestClient, admin: str, interest_ids: dict[str, int]) -> list[dict]:
    events = []
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    for o, (org, contact, city, about, org_events) in enumerate(ORGANIZATIONS):
        email = f"{slug(org)}@{ORG_DOMAIN}"
        org_id, token = sign_up(client, "/api/auth/register/organizer", {
            "name": contact, "email": email, "phone": phone(), "password": PASSWORD,
            "organization_name": org, "contact_email": email, "contact_phone": phone(), "description": about})
        call(client, "POST", f"/api/admin/organizers/{org_id}/approve", admin,
             json={"note": "Organization details verified"})

        for e, (title, category, days, description, sessions) in enumerate(org_events):
            day1 = today + timedelta(days=7 + 3 * (2 * o + e))       # spread over the next ~2 months
            venue, address = RNG.choice(VENUES[city])
            event = call(client, "POST", "/api/organizer/events", token, json={
                "title": title, "description": description, "category": category,
                "starts_at": at(day1, 1, "09:00").isoformat(), "ends_at": at(day1, days, "18:00").isoformat(),
                "timezone": "Asia/Dhaka", "venue_name": venue, "venue_address": address})
            rooms = [call(client, "POST", f"/api/organizer/events/{event['id']}/rooms", token,
                          json={"name": n, "capacity": c, "equipment": ["projector", "mic"]})
                     for n, c in RNG.choice(ROOM_SETS)]
            per_day = [0] * days
            speakers = iter(RNG.sample(SPEAKERS, len(sessions)))     # nobody speaks twice in one event
            for i, (s_title, s_type, tags) in enumerate(sessions):
                day = i % days
                k = per_day[day]
                per_day[day] += 1
                start, end = DAY_SLOTS[k // 2]           # two sessions run in parallel per slot
                call(client, "POST", f"/api/organizer/events/{event['id']}/sessions", token, json={
                    "title": s_title, "session_type": s_type, "category": GROUP[tags[0]],
                    "description": f"{s_title} at {title}, organized by {org}.",
                    "starts_at": at(day1, day + 1, start).isoformat(), "ends_at": at(day1, day + 1, end).isoformat(),
                    "room_id": rooms[k % len(rooms)]["id"], "is_featured": i == 0,
                    "interest_ids": [interest_ids[t] for t in tags], "speaker_names": [next(speakers)]})
            call(client, "POST", f"/api/organizer/events/{event['id']}/staff", token, json={
                "name": f"{RNG.choice(FIRST)} {RNG.choice(LAST)}", "email": f"gate.{slug(title)}@{ORG_DOMAIN}",
                "phone": phone(), "password": PASSWORD, "duty": "Main gate"})
            call(client, "POST", f"/api/organizer/events/{event['id']}/submit", token)
            call(client, "POST", f"/api/admin/events/{event['id']}/approve", admin,
                 json={"note": "Venue, schedule and organizer verified"})
            events.append(event)
        print(f"  {org}: approved, 2 events approved")
    return events


def overlaps(a: dict, b: dict) -> bool:
    return a["starts_at"] < b["ends_at"] and b["starts_at"] < a["ends_at"]


def create_attendees(client: TestClient, interest_ids: dict[str, int]) -> dict:
    stats = {"attendees": 0, "registrations": 0, "full": 0, "views": 0, "saved": 0}
    used = set()
    for n in range(ATTENDEES):
        while True:
            first, last = RNG.choice(FIRST), RNG.choice(LAST)
            if (first, last) not in used or len(used) > 700:
                break
        used.add((first, last))
        email = f"{first}.{last}.{n + 1}@{ATTENDEE_DOMAIN}".lower()
        uid, token = sign_up(client, "/api/auth/register", {
            "name": f"{first} {last}", "email": email, "phone": phone(), "password": PASSWORD})
        stats["attendees"] += 1

        persona = RNG.choice(PERSONAS)
        picks = RNG.sample(persona, min(len(persona), RNG.randint(3, 4)))
        picks += RNG.sample([i for i in interest_ids if i not in picks], RNG.randint(0, 2))
        call(client, "PUT", f"/api/attendees/{uid}/interests", token,
             json={"interest_ids": [interest_ids[p] for p in picks]})
        if RNG.random() < 0.4:
            call(client, "PUT", f"/api/attendees/{uid}/skills", token, json={"skills": RNG.sample(SKILLS, 2)})

        recs = call(client, "GET", f"/api/attendees/{uid}/recommendations?limit=100", token)
        cards = [c for c in [recs.get("best_match"), *recs.get("recommendations", [])] if c]
        for c in RNG.sample(cards, min(len(cards), RNG.randint(2, 6))):        # browsing: open details
            call(client, "POST", f"/api/attendees/{uid}/interactions", token,
                 json={"session_id": c["session_id"], "kind": "view"})
            stats["views"] += 1

        if (n + 1) % 25 == 0:
            print(f"  {n + 1} attendees")
        if RNG.random() < 0.1:          # some people only browse
            continue
        mine: list[dict] = []
        pool = cards[:20]
        weights = [max(c["match_score"], 1) ** 2 for c in pool]
        for _ in range(RNG.randint(2, 6)):
            if not pool:
                break
            c = RNG.choices(pool, weights)[0]
            i = pool.index(c)
            pool.pop(i)
            weights.pop(i)
            if any(overlaps(c, m) for m in mine):
                continue               # a real person cannot attend two sessions at once
            r = client.post(f"/api/sessions/{c['session_id']}/registrations",
                            headers={"Authorization": f"Bearer {token}"})
            if r.status_code == 409 and "full" in r.text:
                stats["full"] += 1
                continue
            if r.status_code != 201:
                raise ApiError(f"register {c['session_id']} -> {r.status_code}: {r.text[:200]}")
            mine.append(c)
            stats["registrations"] += 1
        if pool and RNG.random() < 0.3:                 # saved for later, not registered
            c = RNG.choice(pool)
            call(client, "POST", f"/api/attendees/{uid}/schedule", token, json={"session_id": c["session_id"]})
            stats["saved"] += 1
    return stats


SKILLS_FOR = {AI: ["Python", "PyTorch", "Prompt engineering"], ML: ["Python", "scikit-learn", "TensorFlow"],
              ROB: ["ROS", "C++", "Arduino"], DS: ["SQL", "pandas", "Data analysis"],
              SEC: ["Linux", "Penetration testing", "Networking"], CLOUD: ["Docker", "Kubernetes", "AWS"],
              WEB: ["JavaScript", "React", "Node.js"], IOT: ["Arduino", "Embedded C", "MQTT"],
              NEURO: ["MATLAB", "EEG analysis"], MEDIMG: ["Image processing", "Python"], BIO: ["R", "Biopython"],
              HEALTH: ["Public health", "Data analysis"], RES: ["Academic writing", "Statistics"],
              ENT: ["Pitching", "Business strategy"], HACK: ["Rapid prototyping", "Git"],
              UX: ["Figma", "User research"], CAREER: ["Public speaking", "Leadership"]}
PROJECT_FOR = {AI: "a Bangla customer-support chatbot", ML: "a crop disease classifier from leaf photos",
               ROB: "an autonomous delivery robot for campus", DS: "a dashboard for Dhaka traffic data",
               SEC: "a phishing detection browser extension", CLOUD: "a CI/CD pipeline for a student app",
               WEB: "a marketplace web app for local artisans", IOT: "smart irrigation sensors for farmers",
               NEURO: "EEG signal analysis for sleep studies", MEDIMG: "tumour segmentation in MRI scans",
               BIO: "gene expression analysis for rice varieties", HEALTH: "a maternal health reminder service",
               RES: "a paper on low-resource language models", ENT: "an ed-tech startup for rural schools",
               HACK: "hackathon projects with my team", UX: "a redesign of a mobile banking app",
               CAREER: "a mentoring programme for first-year students"}
ROLES = ["CSE undergraduate", "MSc student", "Software engineer", "Data analyst", "Research assistant",
         "Product designer", "Startup founder", "Lecturer"]
GOALS_BY_ROLE = {"CSE undergraduate": ["Find a mentor", "Find a job or internship", "Find teammates",
                                       "Learn new skills"],
                 "MSc student": ["Find research collaborators", "Share my research", "Find a mentor"],
                 "Software engineer": ["Mentor others", "Learn new skills", "Find teammates"],
                 "Data analyst": ["Learn new skills", "Find a job or internship", "Find teammates"],
                 "Research assistant": ["Share my research", "Find research collaborators"],
                 "Product designer": ["Find teammates", "Mentor others", "Learn new skills"],
                 "Startup founder": ["Hire talent", "Start a startup", "Find teammates"],
                 "Lecturer": ["Mentor others", "Share my research", "Find research collaborators"]}


def login(client: TestClient, email: str) -> str:
    return call(client, "POST", "/api/auth/login", json={"email": email, "password": PASSWORD}, ok=(200,))[
        "access_token"]


def create_networking(client: TestClient, admin: str) -> dict:
    rng = random.Random(2027)
    stats = {"profiles": 0, "requests": 0, "accepted": 0, "declined": 0, "pending": 0}
    people, offset = [], 0
    while True:                       # generated attendees only, never real accounts
        page = call(client, "GET", f"/api/admin/users?role=attendee&q={ATTENDEE_DOMAIN}&limit=200&offset={offset}",
                    admin)
        people += page["users"]
        offset += 200
        if offset >= page["total"]:
            break
    tokens: dict[int, str] = {}
    for u in people:
        token = login(client, u["email"])
        profile = call(client, "GET", f"/api/attendees/{u['id']}/networking/profile", token)
        if profile["opted_in"]:
            tokens[u["id"]] = token
            continue
        if rng.random() >= 0.45 or not profile["interests"]:
            continue
        mine = call(client, "GET", f"/api/attendees/{u['id']}/interests", token)
        names = [i["name"] for i in mine["interests"]]
        role = rng.choice(ROLES)
        focus = rng.sample(names, min(3, len(names)))
        skills = list(dict.fromkeys(mine["skills"] + [k for n in focus for k in SKILLS_FOR[n][:2]]))[:6]
        bio = (f"{role} interested in {', '.join(f.lower() for f in focus[:-1])} and {focus[-1].lower()}. "
               f"Currently working on {PROJECT_FOR[focus[0]]}"
               + (f" and {PROJECT_FOR[focus[1]]}." if len(focus) > 1 else "."))
        call(client, "PUT", f"/api/attendees/{u['id']}/networking/profile", token, json={
            "opted_in": True, "headline": f"{role} · {focus[0]}", "bio": bio, "skills": skills,
            "goals": rng.sample(GOALS_BY_ROLE[role], rng.randint(1, 2)), "linkedin_url": None})
        tokens[u["id"]] = token
        stats["profiles"] += 1

    for uid, token in tokens.items():          # reach out to your best live matches
        if rng.random() >= 0.5:
            continue
        top = call(client, "GET", f"/api/attendees/{uid}/networking/matches?limit=5", token)["matches"]
        for m in top[:rng.randint(1, 2)]:
            if m["connection"] is None and m["user_id"] in tokens:
                r = client.post(f"/api/attendees/{uid}/connections", headers={"Authorization": f"Bearer {token}"},
                                json={"addressee_id": m["user_id"],
                                      "message": "Hi! We have a lot in common - let's connect."})
                stats["requests"] += r.status_code == 201
    for uid, token in tokens.items():          # the other person decides
        for req in call(client, "GET", f"/api/attendees/{uid}/connections", token)["incoming"]:
            roll = rng.random()
            if roll < 0.6:
                call(client, "POST", f"/api/attendees/{uid}/connections/{req['connection_id']}/accept", token)
                stats["accepted"] += 1
            elif roll < 0.75:
                call(client, "POST", f"/api/attendees/{uid}/connections/{req['connection_id']}/decline", token)
                stats["declined"] += 1
            else:
                stats["pending"] += 1
    return stats


def main() -> None:
    if settings.is_production:
        sys.exit("Refusing to populate a production database.")
    for name in ("eventpass", "httpx"):           # keep the 230 "emails" and request lines out of the output
        logging.getLogger(name).setLevel(logging.WARNING)
    client = TestClient(app)
    admin = call(client, "POST", "/api/auth/login", json={
        "email": os.environ.get("EVENTPASS_ADMIN_EMAIL", "admin@eventpass.dev"),
        "password": os.environ.get("EVENTPASS_ADMIN_PASSWORD", PASSWORD)}, ok=(200,))
    if admin["user"]["role"] != "admin":
        sys.exit("That account is not an administrator.")
    probe = client.post("/api/auth/login", json={"email": f"{slug(ORGANIZATIONS[0][0])}@{ORG_DOMAIN}",
                                                 "password": PASSWORD})
    if "--networking" in sys.argv:
        if probe.status_code != 200:
            sys.exit("Run python populate.py first: there are no generated attendees yet.")
        print("Networking ...")
        n = create_networking(client, admin["access_token"])
        print(f"Done: {n['profiles']} new networking profiles, {n['requests']} connection requests "
              f"({n['accepted']} accepted, {n['declined']} declined, {n['pending']} pending).")
        return
    if probe.status_code == 200:
        sys.exit("This database is already populated (the demo organizations exist). "
                 "Use --networking to add only the networking step.")

    groups = call(client, "GET", "/api/interests")["groups"]
    interest_ids = {i["name"]: i["id"] for g in groups for i in g["interests"]}
    missing = set(GROUP) - set(interest_ids)
    if missing:
        sys.exit(f"Interest catalog is missing {sorted(missing)} - run seed.py first.")

    print("Organizations and events ...")
    events = create_organizations(client, admin["access_token"], interest_ids)
    print("Attendees ...")
    stats = create_attendees(client, interest_ids)
    print("Networking ...")
    n = create_networking(client, admin["access_token"])
    print(f"Done: {len(ORGANIZATIONS)} organizations, {len(events)} approved events, {stats['attendees']} attendees, "
          f"{stats['registrations']} registrations ({stats['full']} attempts hit a full session), "
          f"{stats['views']} views, {stats['saved']} saved sessions, {n['profiles']} networking profiles, "
          f"{n['requests']} connection requests ({n['accepted']} accepted).")
    print(f"Logins (password {PASSWORD}): organizers <organization>@{ORG_DOMAIN}, "
          f"attendees <first>.<last>.<n>@{ATTENDEE_DOMAIN}")


if __name__ == "__main__":
    main()
