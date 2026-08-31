'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import { MemberForm } from '../../components/MemberForm';
import { api, ApiError, type FamilyMember, type HouseholdLocation } from '../../lib/api';
import { getOrCreateUserId } from '../../lib/identity';

type Step = 'members' | 'location' | 'review';

const EMPTY_LOCATION: HouseholdLocation = {
  label: 'Home',
  address_line: '',
  city: '',
  postal_code: '',
  country: 'IN',
};

/**
 * Create Family: add member -> add more -> set location (manual entry
 * only) -> review -> save. Nothing here is hardcoded - saving calls the
 * real backend (POST /v1/households, /members, /location), which persists
 * to Firestore. This is the flow that replaces the old mock dashboard data.
 */
export default function CreateFamilyPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>('members');
  const [members, setMembers] = useState<Omit<FamilyMember, 'id'>[]>([]);
  const [addingMember, setAddingMember] = useState(true);
  const [location, setLocation] = useState<HouseholdLocation>(EMPTY_LOCATION);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function addMember(member: Omit<FamilyMember, 'id'>) {
    setMembers((prev) => [...prev, member]);
    setAddingMember(false);
  }

  function removeMember(index: number) {
    setMembers((prev) => prev.filter((_, i) => i !== index));
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      const userId = getOrCreateUserId();
      const household = await api.createHousehold(userId);
      for (const member of members) {
        await api.addMember(household.id, member);
      }
      if (location.address_line.trim() && location.city.trim()) {
        await api.updateLocation(household.id, location);
      }
      router.push('/');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save your household. Please try again.');
      setSaving(false);
    }
  }

  return (
    <main className="min-h-screen bg-[#f7f4ee] px-5 py-8 text-[#20231f] sm:px-8">
      <div className="mx-auto max-w-3xl">
        <p className="text-sm font-semibold uppercase tracking-[0.12em] text-[#5f6f52]">Family setup</p>
        <h1 className="mt-2 text-3xl font-semibold">Tell Fam Agent about your household</h1>
        <p className="mt-2 text-sm text-[#5c6259]">
          This is saved to your real household profile - Fam Agent uses it for every mission, so it only needs to
          be entered once.
        </p>

        <ol className="mt-6 flex gap-4 text-sm font-semibold text-[#7c8277]">
          <li className={step === 'members' ? 'text-[#405238]' : ''}>1. Members</li>
          <li className={step === 'location' ? 'text-[#405238]' : ''}>2. Location</li>
          <li className={step === 'review' ? 'text-[#405238]' : ''}>3. Review &amp; save</li>
        </ol>

        {step === 'members' ? (
          <section className="mt-6 space-y-4">
            {members.map((member, index) => (
              <div
                key={`${member.label}-${index}`}
                className="flex items-center justify-between rounded-lg border border-[#ded7ca] bg-white p-4"
              >
                <div>
                  <p className="font-semibold">{member.label}</p>
                  <p className="text-sm text-[#6a7065]">
                    {member.age} years - {member.gender}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => removeMember(index)}
                  className="text-sm font-semibold text-[#7a4938]"
                >
                  Remove
                </button>
              </div>
            ))}

            {addingMember ? (
              <MemberForm
                onSave={addMember}
                onCancel={members.length > 0 ? () => setAddingMember(false) : undefined}
              />
            ) : (
              <button
                type="button"
                onClick={() => setAddingMember(true)}
                className="w-full rounded-lg border border-dashed border-[#b9c2ac] px-4 py-3 text-sm font-semibold text-[#536b45]"
              >
                + Add another family member
              </button>
            )}

            <div className="flex justify-end">
              <button
                type="button"
                disabled={members.length === 0}
                onClick={() => {
                  setAddingMember(false);
                  setStep('location');
                }}
                className="rounded-md bg-[#536b45] px-5 py-2 text-sm font-semibold text-white disabled:opacity-40"
              >
                Next: location
              </button>
            </div>
          </section>
        ) : null}

        {step === 'location' ? (
          <section className="mt-6 space-y-4 rounded-lg border border-[#d7cebf] bg-white p-4">
            <p className="text-sm text-[#5c6259]">
              Manual entry for now - this powers store discovery, weather, and route planning later. We never guess
              a location for you.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label className="text-sm font-semibold" htmlFor="loc-address">
                  Address
                </label>
                <input
                  id="loc-address"
                  value={location.address_line}
                  onChange={(event) => setLocation({ ...location, address_line: event.target.value })}
                  className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="text-sm font-semibold" htmlFor="loc-city">
                  City
                </label>
                <input
                  id="loc-city"
                  value={location.city}
                  onChange={(event) => setLocation({ ...location, city: event.target.value })}
                  className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="text-sm font-semibold" htmlFor="loc-postal">
                  Postal code
                </label>
                <input
                  id="loc-postal"
                  value={location.postal_code ?? ''}
                  onChange={(event) => setLocation({ ...location, postal_code: event.target.value })}
                  className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div className="flex justify-between">
              <button
                type="button"
                onClick={() => setStep('members')}
                className="rounded-md px-4 py-2 text-sm font-semibold text-[#7c8277]"
              >
                Back
              </button>
              <button
                type="button"
                onClick={() => setStep('review')}
                className="rounded-md bg-[#536b45] px-5 py-2 text-sm font-semibold text-white"
              >
                Next: review
              </button>
            </div>
          </section>
        ) : null}

        {step === 'review' ? (
          <section className="mt-6 space-y-4">
            <div className="rounded-lg border border-[#d7cebf] bg-white p-4">
              <h2 className="font-semibold">Members ({members.length})</h2>
              <ul className="mt-2 space-y-1 text-sm text-[#4f554c]">
                {members.map((member, index) => (
                  <li key={`${member.label}-${index}`}>
                    {member.label} - {member.age} years, {member.gender}
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded-lg border border-[#d7cebf] bg-white p-4">
              <h2 className="font-semibold">Location</h2>
              <p className="mt-2 text-sm text-[#4f554c]">
                {location.address_line ? `${location.address_line}, ${location.city}` : 'Not set yet'}
              </p>
            </div>

            {error ? <p className="rounded-md bg-[#fdecea] px-4 py-3 text-sm text-[#7a4938]">{error}</p> : null}

            <div className="flex justify-between">
              <button
                type="button"
                onClick={() => setStep('location')}
                className="rounded-md px-4 py-2 text-sm font-semibold text-[#7c8277]"
              >
                Back
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={handleSave}
                className="rounded-md bg-[#536b45] px-5 py-2 text-sm font-semibold text-white disabled:opacity-40"
              >
                {saving ? 'Saving...' : 'Save household'}
              </button>
            </div>
          </section>
        ) : null}
      </div>
    </main>
  );
}
