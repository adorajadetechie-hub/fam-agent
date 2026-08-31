'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { api, ApiError, type Household, type Mission } from './lib/api';
import { getOrCreateUserId } from './lib/identity';

const STATE_LABEL: Record<string, string> = {
  created: 'Created',
  understanding: 'Understanding',
  planning: 'Planning',
  scheduled: 'Scheduled',
  monitoring: 'Monitoring',
  shopping_active: 'Shopping',
  replanning: 'Replanning',
  completed: 'Completed',
  waiting_for_user: 'Waiting on you',
  waiting_for_approval: 'Waiting for approval',
  failed: 'Failed',
};

/**
 * Fam Agent Home - the application entry point.
 *
 * Loads the household actually saved for this browser (via the backend,
 * backed by Firestore), sends the user to Create Family if none exists
 * yet, and otherwise gives them a single goal input that starts a real,
 * persistent mission. Nothing on this page is hardcoded or mock data.
 */
export default function HomePage() {
  const router = useRouter();
  const [household, setHousehold] = useState<Household | null>(null);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [loading, setLoading] = useState(true);
  const [goal, setGoal] = useState('');
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const userId = getOrCreateUserId();
    if (!userId) return; // server render pass - localStorage isn't available yet

    api
      .getHouseholdByUser(userId)
      .then(async (found) => {
        setHousehold(found);
        setMissions(await api.listMissionsForHousehold(found.id));
      })
      .catch((err) => {
        if (!(err instanceof ApiError && err.status === 404)) {
          setError('Could not reach Fam Agent right now. Is the backend running?');
        }
      })
      .finally(() => setLoading(false));
  }, []);

  async function startMission() {
    if (!household || !goal.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const mission = await api.createMission(household.id, goal.trim());
      router.push(`/mission/${mission.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not start that mission. Please try again.');
      setCreating(false);
    }
  }

  if (loading) {
    return <main className="min-h-screen bg-[#f7f4ee] px-8 py-8 text-[#20231f]">Loading Fam Agent...</main>;
  }

  if (!household) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#f7f4ee] px-5 text-[#20231f]">
        <div className="max-w-md rounded-lg border border-[#d7cebf] bg-white p-8 text-center shadow-sm">
          <p className="text-sm font-semibold uppercase tracking-[0.12em] text-[#5f6f52]">Fam Agent</p>
          <h1 className="mt-3 text-2xl font-semibold">Let&apos;s set up your household</h1>
          <p className="mt-3 text-sm text-[#5c6259]">
            Fam Agent plans real shopping and errand missions around your family - it needs your household profile
            first.
          </p>
          {error ? <p className="mt-3 text-sm text-[#7a4938]">{error}</p> : null}
          <button
            type="button"
            onClick={() => router.push('/family/new')}
            className="mt-6 rounded-md bg-[#536b45] px-5 py-2 text-sm font-semibold text-white"
          >
            Create your family
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-[#f7f4ee] px-5 py-8 text-[#20231f] sm:px-8">
      <div className="mx-auto max-w-4xl">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-semibold uppercase tracking-[0.12em] text-[#5f6f52]">Fam Agent</p>
            <h1 className="mt-2 text-3xl font-semibold">What does your family need?</h1>
          </div>
          <Link href="/family" className="text-sm font-semibold text-[#536b45]">
            Family profile ({household.members.length} members)
          </Link>
        </div>

        <section className="mt-6 rounded-lg border border-[#d7cebf] bg-white p-5 shadow-sm">
          <textarea
            value={goal}
            onChange={(event) => setGoal(event.target.value)}
            placeholder="e.g. Plan this week's groceries under ₹2000 / INR 2000, or help me plan shopping before the weekend"
            rows={3}
            className="w-full resize-none rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
          />
          {error ? <p className="mt-2 text-sm text-[#7a4938]">{error}</p> : null}
          <div className="mt-3 flex justify-end">
            <button
              type="button"
              disabled={creating || !goal.trim()}
              onClick={startMission}
              className="rounded-md bg-[#536b45] px-5 py-2 text-sm font-semibold text-white disabled:opacity-40"
            >
              {creating ? 'Starting mission...' : 'Start mission'}
            </button>
          </div>
        </section>

        <section className="mt-8">
          <h2 className="text-lg font-semibold">Missions</h2>
          {missions.length === 0 ? (
            <p className="mt-3 text-sm text-[#7c8277]">No missions yet - give Fam Agent a goal above to start one.</p>
          ) : (
            <ul className="mt-3 space-y-3">
              {missions
                .slice()
                .reverse()
                .map((mission) => (
                  <li key={mission.id}>
                    <Link
                      href={`/mission/${mission.id}`}
                      className="flex items-center justify-between rounded-lg border border-[#ded7ca] bg-white p-4 hover:border-[#b9c2ac]"
                    >
                      <span className="font-medium">{mission.original_goal}</span>
                      <span className="rounded-full bg-[#f0eee8] px-2 py-1 text-xs font-semibold text-[#596052]">
                        {STATE_LABEL[mission.state] ?? mission.state}
                      </span>
                    </Link>
                  </li>
                ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
