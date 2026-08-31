# Fam Agent

An autonomous family shopping and errand coordinator, built for the Google
All Things Agentic Hackathon. A household gives Fam Agent a goal ("Plan
this month's groceries within 20000") and it plans, persists, and adapts a
real mission around that household's saved profile - replanning on its own
when circumstances change, not just answering one chat message.

This repo has two independently deployed services:

- **`app/`** - the Next.js/Vite frontend (Family Setup, Fam Agent Home,
  Family Profile, Mission), deployed to Cloudflare Workers via `vinext`.
- **`backend/`** - the Python/Google ADK backend (the single orchestrator
  agent, Firestore persistence, the mission runtime), deployed to Cloud
  Run. See `backend/README.md` for the architecture, setup, and how to run
  its tests.

## Running locally

    # Backend (see backend/README.md for full setup)
    cd backend && uvicorn app.main:app --reload

    # Frontend, in another terminal
    cp .env.example .env.local   # FAM_AGENT_API_URL + FAM_AGENT_API_TOKEN
                                  # (server-side only - the browser calls the
                                  # same-origin /api/fam-agent proxy, never
                                  # the backend directly; see backend/README.md's
                                  # "Securing the API")
    npm install
    npm run dev

Then open the frontend: it sends you to Create Family first if no
household is saved yet, then to Fam Agent Home to start a real mission,
which lands on the Mission page - a compact autonomous mission dashboard
(lifecycle progress, plan summary, family constraints, required items with
shopping-progress actions, an Agent context card showing whether family,
inventory, location, weather, stores, and route were actually checked for
this mission, and a real agent-event timeline) rather than a single chat
response. A "Manage family" link on the Mission page and a "Family
profile" link from home both go to the Family Profile page to add, edit,
or remove members, set location, and track inventory. See
`backend/README.md`'s "Run locally" and "Shopping lifecycle" sections for
the underlying API calls, including how to trigger an external
observation and watch the agent replan on its own.

## No dummy data

There is no hardcoded family or mission anywhere in the application path -
`get_family_profile` and every screen read the household actually created
through Create Family, persisted in Firestore. See
`backend/README.md`'s "No dummy data in the app path" section.
