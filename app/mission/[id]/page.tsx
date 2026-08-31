'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { api, type ItemStatus, type Mission, type MissionEvent } from '../../lib/api';

const STATE_LABEL: Record<string, string> = {
  created: 'Planning',
  understanding: 'Planning',
  planning: 'Planning',
  scheduled: 'Planning',
  monitoring: 'Monitoring',
  shopping_active: 'Shopping',
  replanning: 'Replanning',
  completed: 'Completed',
  waiting_for_user: 'Waiting on you',
  waiting_for_approval: 'Waiting for approval',
  failed: 'Failed',
};

/** The 5-stage track the product spec calls for. Every pre-monitoring
 * state (created/understanding/planning/scheduled, plus the two waiting
 * states - they're still "getting the plan sorted") buckets into
 * "Planning"; `failed` isn't part of the forward track and gets its own
 * banner instead. */
const PROGRESS_STAGES = ['Planning', 'Monitoring', 'Replanning', 'Shopping', 'Completed'] as const;

function progressStageIndex(state: string): number {
  switch (state) {
    case 'monitoring':
      return 1;
    case 'replanning':
      return 2;
    case 'shopping_active':
      return 3;
    case 'completed':
      return 4;
    default:
      return 0;
  }
}

const STATIC_EVENT_LABEL: Record<string, string> = {
  MISSION_CREATED: 'Mission created',
  MISSION_PLANNED: 'Plan created',
  EXTERNAL_OBSERVATION_RECEIVED: 'Change detected',
  MISSION_RESUMED: 'Mission resumed',
  REPLAN_REQUESTED: 'Replan requested',
  MISSION_REPLANNED: 'Plan revised',
  SHOPPING_STARTED: 'Shopping started',
  MISSION_COMPLETED: 'Mission completed',
  MISSION_FAILED: 'Mission failed',
};

// TOOL_CALLED's summary is always "Called <tool_name>." (see
// MissionRuntime._log call sites) - a real record of which tool actually
// ran this cycle, not a decorative label. propose_mission_plan is
// deliberately excluded: MISSION_PLANNED/MISSION_REPLANNED already narrate
// that outcome, so showing the raw tool call too would just be noise.
const TOOL_EVENT_LABEL: Record<string, string> = {
  get_family_profile: 'Family profile checked',
  check_inventory: 'Inventory checked',
  get_weather_forecast: 'Weather checked',
  find_nearby_stores: 'Stores discovered',
  plan_route: 'Route planned',
  recall_memory: 'Memory recalled',
  save_memory: 'Memory saved',
  get_product_guidance: 'Product guidance checked',
};

/** Real tool name from a TOOL_CALLED event's summary ("Called <tool_name>."
 * - see MissionRuntime._log call sites), or null for any other event type
 * or an unrecognized summary shape. The one place this regex lives - both
 * describeEvent and the Agent context card's "was X actually called"
 * checks go through this instead of re-parsing event summaries themselves. */
function toolNameFromEvent(event: MissionEvent): string | null {
  if (event.type !== 'TOOL_CALLED') return null;
  const match = /^Called (\w+)/.exec(event.summary);
  return match ? match[1] : null;
}

/** Every real tool name actually called at least once in this mission's
 * event log so far - lets the Agent context card tell "checked, nothing to
 * show" apart from "never checked" instead of treating both the same. */
function calledToolNames(events: MissionEvent[]): Set<string> {
  const names = new Set<string>();
  for (const event of events) {
    const toolName = toolNameFromEvent(event);
    if (toolName) names.add(toolName);
  }
  return names;
}

/** Turns one real mission event into a short label for the Agent Updates
 * list, or null to leave it out entirely - e.g. an unrecognized tool call,
 * or a MISSION_PAUSED into a state other than monitoring (waiting states
 * already have their own callouts above; a paused shopping trip is
 * already announced by SHOPPING_STARTED). Never invents an event that
 * didn't happen - only relabels the real ones. */
function describeEvent(event: MissionEvent): string | null {
  const toolName = toolNameFromEvent(event);
  if (toolName) return TOOL_EVENT_LABEL[toolName] ?? null;
  if (event.type === 'TOOL_CALLED') return null;
  if (event.type === 'MISSION_PAUSED') {
    return event.summary.includes('state monitoring') ? 'Monitoring started' : null;
  }
  return STATIC_EVENT_LABEL[event.type] ?? null;
}

const ITEM_STATUS_LABEL: Record<ItemStatus, string> = {
  pending: 'Pending',
  completed: 'Completed',
  unavailable: 'Unavailable',
  skipped: 'Skipped',
};

const ITEM_STATUS_STYLE: Record<ItemStatus, string> = {
  pending: 'bg-[#f0eee8] text-[#596052]',
  completed: 'bg-[#dfe8d2] text-[#405238]',
  unavailable: 'bg-[#f8d9d9] text-[#7a2c2c]',
  skipped: 'bg-[#f0eee8] text-[#7c8277]',
};

/** Display-only heading, never a decision input: the spec asks for a
 * concise title instead of the full original prompt as an <h1>. Built
 * from Gemini's own interpreted_requirements (already a real, concise
 * restatement of the goal) when available, otherwise a truncation of the
 * raw goal - either way this is styling, not extraction feeding logic. */
function deriveMissionTitle(mission: Mission): string {
  const source = mission.interpreted_requirements?.trim() || mission.original_goal.trim();
  const firstSentence = source.split(/(?<=[.!?])\s/)[0] ?? source;
  if (firstSentence.length <= 48) return firstSentence;
  return `${firstSentence.slice(0, 45).trimEnd()}...`;
}

function formatBudget(mission: Mission): string | null {
  if (mission.budget == null) return null;
  const amount = mission.budget.toLocaleString();
  return mission.currency === 'INR' ? `₹${amount} budget` : `${amount} ${mission.currency} budget`;
}

/** Compact metadata line, e.g. "₹3,500 budget • 1 week • Thanjavur • Monitoring" -
 * every segment comes from a real structured field and is skipped when
 * that field isn't set, rather than showing a placeholder. */
function metadataLine(mission: Mission): string {
  const parts = [
    formatBudget(mission),
    mission.duration && mission.duration !== 'N/A' ? mission.duration : null,
    mission.location_context && mission.location_context !== 'N/A' ? mission.location_context : null,
    STATE_LABEL[mission.state] ?? mission.state,
  ].filter((part): part is string => Boolean(part));
  return parts.join(' • ');
}

/** Mission view: an autonomous mission dashboard - concise header,
 * lifecycle progress, structured plan summary, family constraints,
 * required items with shopping-progress actions, inventory/weather/store/
 * route context, and a real agent-event timeline. Polls the backend
 * rather than assuming a single request/response is the whole story - the
 * mission is a durable, resumable record that keeps moving on its own
 * (e.g. replanning around an external observation) between polls. */
export default function MissionPage() {
  const params = useParams<{ id: string }>();
  const missionId = params.id;
  const [mission, setMission] = useState<Mission | null>(null);
  const [events, setEvents] = useState<MissionEvent[]>([]);
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const [nextMission, nextEvents] = await Promise.all([
      api.getMission(missionId),
      api.listMissionEvents(missionId),
    ]);
    setMission(nextMission);
    setEvents(nextEvents);
  }

  useEffect(() => {
    // Fetch-on-mount + poll is the intentional pattern here (a durable,
    // resumable mission genuinely needs to reflect server-side state
    // changes) - disabling the two rules below rather than the pattern.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
    const interval = setInterval(refresh, 4000);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [missionId]);

  async function submitAnswer() {
    if (!answer.trim()) return;
    setBusy(true);
    try {
      const updated = await api.answerMission(missionId, answer);
      setMission(updated);
      setAnswer('');
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function approveRequirement(approvalId: string) {
    setBusy(true);
    try {
      const updated = await api.approveMission(missionId, approvalId);
      setMission(updated);
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function startShopping() {
    setBusy(true);
    try {
      const updated = await api.startShopping(missionId);
      setMission(updated);
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function markItem(itemName: string, status: ItemStatus) {
    setBusy(true);
    try {
      const updated = await api.markItemStatus(missionId, itemName, status);
      setMission(updated);
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function completeShopping() {
    setBusy(true);
    try {
      const updated = await api.completeMission(missionId);
      setMission(updated);
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  if (!mission) {
    return <main className="min-h-screen bg-[#f7f4ee] px-8 py-8 text-[#20231f]">Loading mission...</main>;
  }

  const stageIndex = progressStageIndex(mission.state);
  const visibleEvents = events
    .map((event) => ({ event, label: describeEvent(event) }))
    .filter((entry): entry is { event: MissionEvent; label: string } => entry.label !== null)
    .reverse();

  // Agent context card: every row reflects a real tool call (from the real
  // event log) or a real mission field - "checked" only means the tool
  // actually ran during this mission, and a tool that ran but came back
  // empty is shown as "unavailable/not configured" rather than looking the
  // same as "never checked". Nothing here is invented.
  const calledTools = calledToolNames(events);
  const familyChecked = calledTools.has('get_family_profile');
  const inventoryChecked = calledTools.has('check_inventory');
  const locationValue =
    mission.location_context && mission.location_context !== 'N/A' ? mission.location_context : 'Not set';
  const weatherDecision = mission.weather_decision;
  const weatherChecked = Boolean(weatherDecision && (weatherDecision.summary || weatherDecision.recommended_window));
  const weatherValue =
    weatherChecked && weatherDecision
      ? (weatherDecision.recommended_window ?? weatherDecision.summary ?? '')
      : calledTools.has('get_weather_forecast')
        ? 'Weather unavailable or not configured'
        : 'Not checked yet';
  const storesChecked = mission.store_recommendations.length > 0;
  const storesValue = storesChecked
    ? `${mission.store_recommendations.length} found - top: ${mission.store_recommendations[0].name}`
    : calledTools.has('find_nearby_stores')
      ? 'Store discovery unavailable or not configured'
      : 'Not checked yet';
  const routeStopCount = mission.route_plan?.ordered_stops.length ?? 0;
  const routeChecked = routeStopCount > 0;
  const routeValue = routeChecked
    ? `${routeStopCount} stop${routeStopCount === 1 ? '' : 's'} planned`
    : calledTools.has('plan_route')
      ? 'Route unavailable or not configured'
      : 'Not checked yet';
  const agentContextRows: { label: string; value: string; checked: boolean }[] = [
    { label: 'Family profile', value: familyChecked ? 'Checked' : 'Not checked yet', checked: familyChecked },
    { label: 'Inventory', value: inventoryChecked ? 'Checked' : 'Not checked yet', checked: inventoryChecked },
    { label: 'Location', value: locationValue, checked: locationValue !== 'Not set' },
    { label: 'Weather', value: weatherValue, checked: weatherChecked },
    { label: 'Stores', value: storesValue, checked: storesChecked },
    { label: 'Route', value: routeValue, checked: routeChecked },
  ];

  return (
    <main className="min-h-screen bg-[#f7f4ee] px-5 py-8 text-[#20231f] sm:px-8">
      <div className="mx-auto max-w-5xl">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/" className="text-sm font-semibold text-[#536b45]">
            &larr; Fam Agent home
          </Link>
          <Link href="/family" className="text-sm font-semibold text-[#536b45]">
            Manage family &rarr;
          </Link>
        </div>

        <h1 className="mt-4 text-2xl font-semibold">{deriveMissionTitle(mission)}</h1>
        <p className="mt-1 text-sm text-[#7c8277]">{metadataLine(mission)}</p>

        {mission.state === 'failed' ? (
          <div className="mt-4 rounded-lg border border-[#e3a3a3] bg-[#fbe9e9] p-3 text-sm font-semibold text-[#7a2c2c]">
            This mission failed and needs a fresh look.
          </div>
        ) : (
          <section className="mt-5 rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
            <ol className="flex items-center">
              {PROGRESS_STAGES.map((stage, index) => (
                <li key={stage} className="flex flex-1 items-center last:flex-none">
                  <div className="flex flex-col items-center gap-1">
                    <span
                      className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold ${
                        index <= stageIndex ? 'bg-[#536b45] text-white' : 'bg-[#eae6dc] text-[#9aa093]'
                      }`}
                    >
                      {index + 1}
                    </span>
                    <span
                      className={`text-xs font-semibold ${index <= stageIndex ? 'text-[#405238]' : 'text-[#9aa093]'}`}
                    >
                      {stage}
                    </span>
                  </div>
                  {index < PROGRESS_STAGES.length - 1 ? (
                    <span className={`mx-2 h-0.5 flex-1 ${index < stageIndex ? 'bg-[#536b45]' : 'bg-[#eae6dc]'}`} />
                  ) : null}
                </li>
              ))}
            </ol>

            {mission.state === 'monitoring' ? (
              <p className="mt-4 text-sm text-[#4f554c]">
                <span className="font-semibold text-[#405238]">Monitoring: </span>
                Fam Agent is watching for anything that could affect this plan - weather, store
                closures, or a new family request - and will replan automatically if something
                changes.
              </p>
            ) : null}
            {mission.state === 'shopping_active' ? (
              <p className="mt-4 text-sm text-[#4f554c]">
                <span className="font-semibold text-[#405238]">Shopping: </span>
                Mark items below as you go. If something turns out to be unavailable, mark it that
                way and Fam Agent will decide whether the plan needs to change.
              </p>
            ) : null}
            {mission.state === 'replanning' ? (
              <p className="mt-4 text-sm text-[#4f554c]">
                <span className="font-semibold text-[#405238]">Replanning: </span>
                Fam Agent is re-evaluating the plan around a new change.
              </p>
            ) : null}
          </section>
        )}

        <div className="mt-5 grid gap-5 lg:grid-cols-[2fr_1fr]">
          <div className="space-y-5">
            {mission.pending_question ? (
              <section className="rounded-lg border border-[#e3c98f] bg-[#fff8e6] p-4">
                <p className="font-semibold text-[#785231]">Fam Agent needs one thing from you</p>
                <p className="mt-2 text-sm text-[#785231]">{mission.pending_question}</p>
                <div className="mt-3 flex gap-3">
                  <input
                    value={answer}
                    onChange={(event) => setAnswer(event.target.value)}
                    onKeyDown={(event) => event.key === 'Enter' && submitAnswer()}
                    placeholder="Your answer"
                    className="flex-1 rounded-md border border-[#d7cebf] bg-white px-3 py-2 text-sm"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={submitAnswer}
                    className="rounded-md bg-[#536b45] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40"
                  >
                    Send
                  </button>
                </div>
              </section>
            ) : null}

            {mission.approval_requirements.some((a) => !a.approved) ? (
              <section className="rounded-lg border border-[#e3c98f] bg-[#fff8e6] p-4">
                <p className="font-semibold text-[#785231]">Needs your approval before Fam Agent continues</p>
                <ul className="mt-3 space-y-2">
                  {mission.approval_requirements
                    .filter((a) => !a.approved)
                    .map((a) => (
                      <li
                        key={a.id}
                        className="flex items-center justify-between gap-3 rounded-md bg-white px-3 py-2 text-sm"
                      >
                        <span className="text-[#4f554c]">{a.description}</span>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => approveRequirement(a.id)}
                          className="shrink-0 rounded-md bg-[#536b45] px-3 py-1 text-xs font-semibold text-white disabled:opacity-40"
                        >
                          Approve
                        </button>
                      </li>
                    ))}
                </ul>
              </section>
            ) : null}

            <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
              <h2 className="mb-3 text-lg font-semibold">Plan summary</h2>
              <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
                {mission.budget != null ? (
                  <div>
                    <dt className="text-[#7c8277]">Budget</dt>
                    <dd className="font-semibold">
                      {mission.currency === 'INR' ? '₹' : ''}
                      {mission.budget.toLocaleString()}
                      {mission.currency !== 'INR' ? ` ${mission.currency}` : ''}
                    </dd>
                  </div>
                ) : null}
                <div>
                  <dt className="text-[#7c8277]">Required items</dt>
                  <dd className="font-semibold">{mission.required_items.length}</dd>
                </div>
                {mission.shopping_window ? (
                  <div>
                    <dt className="text-[#7c8277]">Recommended window</dt>
                    <dd className="font-semibold">{mission.shopping_window}</dd>
                  </div>
                ) : null}
              </dl>
              {mission.decision_summary ? (
                <p className="mt-3 text-sm text-[#4f554c]">{mission.decision_summary}</p>
              ) : mission.current_plan ? (
                <p className="mt-3 text-sm text-[#4f554c]">{mission.current_plan}</p>
              ) : (
                <p className="mt-3 text-sm text-[#7c8277]">Fam Agent is still working this out.</p>
              )}
            </section>

            {mission.family_constraints.length > 0 ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-3 text-lg font-semibold">Family constraints</h2>
                <div className="flex flex-wrap gap-2">
                  {mission.family_constraints.map((constraint) => (
                    <span
                      key={constraint}
                      className="rounded-full bg-[#f3ede0] px-3 py-1 text-xs font-semibold text-[#6b5a35]"
                    >
                      {constraint}
                    </span>
                  ))}
                </div>
              </section>
            ) : null}

            <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-lg font-semibold">Required items</h2>
                {mission.state === 'monitoring' ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={startShopping}
                    className="rounded-md bg-[#536b45] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
                  >
                    Start shopping
                  </button>
                ) : null}
                {mission.state === 'shopping_active' ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={completeShopping}
                    className="rounded-md bg-[#536b45] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
                  >
                    Complete shopping
                  </button>
                ) : null}
              </div>
              {mission.required_items.length === 0 ? (
                <p className="text-sm text-[#7c8277]">Nothing decided yet.</p>
              ) : (
                <ul className="space-y-2">
                  {mission.required_items.map((item) => (
                    <li
                      key={item.name}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-white px-3 py-2 text-sm"
                    >
                      <span>
                        {item.name} <span className="text-[#7c8277]">({item.quantity})</span>
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="rounded-full bg-[#f0eee8] px-2 py-1 text-xs font-semibold text-[#596052]">
                          {item.importance}
                        </span>
                        <span className={`rounded-full px-2 py-1 text-xs font-semibold ${ITEM_STATUS_STYLE[item.status]}`}>
                          {ITEM_STATUS_LABEL[item.status]}
                        </span>
                        {mission.state === 'shopping_active' ? (
                          <div className="flex gap-1">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => markItem(item.name, 'completed')}
                              className="rounded-md border border-[#c9d6bd] px-2 py-1 text-xs font-semibold text-[#405238] disabled:opacity-40"
                            >
                              Got it
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => markItem(item.name, 'unavailable')}
                              className="rounded-md border border-[#e3c9c9] px-2 py-1 text-xs font-semibold text-[#7a2c2c] disabled:opacity-40"
                            >
                              Unavailable
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => markItem(item.name, 'skipped')}
                              className="rounded-md border border-[#d7cebf] px-2 py-1 text-xs font-semibold text-[#7c8277] disabled:opacity-40"
                            >
                              Skip
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {mission.completion_result ? (
              <section className="rounded-lg border border-[#c9d6bd] bg-[#f3f7ee] p-4">
                <h2 className="mb-2 text-lg font-semibold text-[#405238]">Mission completed</h2>
                <p className="text-sm text-[#4f554c]">{mission.completion_result.summary}</p>
              </section>
            ) : null}

            {mission.inventory_impact.length > 0 ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-3 text-lg font-semibold">Inventory impact</h2>
                <ul className="space-y-1 text-sm text-[#4f554c]">
                  {mission.inventory_impact.map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
              </section>
            ) : null}

            {mission.weather_decision && (mission.weather_decision.recommended_window || mission.weather_decision.summary) ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-2 text-lg font-semibold">Weather / best time</h2>
                {mission.weather_decision.recommended_window ? (
                  <p className="text-sm font-semibold text-[#405238]">
                    Best shopping window: {mission.weather_decision.recommended_window}
                  </p>
                ) : null}
                {mission.weather_decision.summary ? (
                  <p className="mt-1 text-sm text-[#4f554c]">{mission.weather_decision.summary}</p>
                ) : null}
              </section>
            ) : null}

            {mission.store_recommendations.length > 0 ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-3 text-lg font-semibold">Recommended stores</h2>
                <ul className="space-y-2 text-sm">
                  {mission.store_recommendations.map((store) => (
                    <li key={store.name} className="rounded-md bg-white px-3 py-2">
                      <p className="font-semibold">{store.name}</p>
                      <p className="text-[#7c8277]">
                        {[store.reason, store.distance, store.hours].filter(Boolean).join(' • ')}
                      </p>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {mission.route_plan && mission.route_plan.ordered_stops.length > 0 ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-2 text-lg font-semibold">Route</h2>
                <ol className="list-decimal space-y-1 pl-5 text-sm text-[#4f554c]">
                  {mission.route_plan.ordered_stops.map((stop) => (
                    <li key={stop}>{stop}</li>
                  ))}
                </ol>
                {mission.route_plan.eta_minutes != null ? (
                  <p className="mt-2 text-sm text-[#7c8277]">Estimated travel time: {mission.route_plan.eta_minutes} min</p>
                ) : null}
              </section>
            ) : null}

            {mission.replanning_history.length > 0 ? (
              <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
                <h2 className="mb-3 text-lg font-semibold">Replanning history</h2>
                <ul className="space-y-3">
                  {mission.replanning_history.map((event) => (
                    <li key={event.id} className="rounded-md bg-[#fff3df] px-3 py-2 text-sm text-[#785231]">
                      <p className="font-semibold">{event.reason}</p>
                      <p>{event.summary}</p>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <section className="rounded-lg border border-[#d7cebf] bg-[#fdfcf9] p-4">
              <h2 className="mb-3 text-lg font-semibold">Agent updates</h2>
              {visibleEvents.length === 0 ? (
                <p className="text-sm text-[#7c8277]">No updates yet.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {visibleEvents.map(({ event, label }) => (
                    <li key={event.id} className="flex gap-3">
                      <span className="w-40 shrink-0 font-semibold text-[#7c8277]">{label}</span>
                      <span className="text-[#4f554c]">{event.summary}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <aside className="space-y-5">
            <section className="rounded-lg border border-[#d7cebf] bg-white p-4">
              <h2 className="font-semibold">Agent context</h2>
              <p className="mt-1 text-xs text-[#7c8277]">
                What Fam Agent has actually checked for this mission so far - family, inventory,
                location, weather, stores, and route, from real tool calls and mission fields.
              </p>
              <dl className="mt-3 space-y-3 text-sm">
                {agentContextRows.map((row) => (
                  <div key={row.label}>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-[#9aa093]">{row.label}</dt>
                    <dd className={`mt-0.5 ${row.checked ? 'font-medium text-[#405238]' : 'text-[#7c8277]'}`}>
                      {row.value}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>

            <section className="rounded-lg border border-[#d7cebf] bg-white p-4">
              <h2 className="mb-3 font-semibold">Mission details</h2>
              <dl className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <dt className="text-[#7c8277]">Budget</dt>
                  <dd>{mission.budget != null ? `${mission.budget} ${mission.currency}` : 'Not set'}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#7c8277]">Duration</dt>
                  <dd>{mission.duration}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-[#7c8277]">Location</dt>
                  <dd>{mission.location_context}</dd>
                </div>
              </dl>
            </section>
          </aside>
        </div>
      </div>
    </main>
  );
}
