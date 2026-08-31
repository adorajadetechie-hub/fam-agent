'use client';

import { useState } from 'react';

import type { FamilyMember } from '../lib/api';
import { TagInput } from './TagInput';

const EMPTY_MEMBER: Omit<FamilyMember, 'id'> = {
  label: '',
  age: 0,
  gender: '',
  diet_type: null,
  preferred_cuisines: [],
  likes: [],
  dislikes: [],
  foods_to_avoid: [],
  food_preferences: [],
  temporary_illness: 'N/A',
  allergies: ['N/A'],
  medical_conditions: ['N/A'],
  medicine_reminders: ['N/A'],
};

const DIET_TYPES = ['Vegetarian', 'Non-Vegetarian', 'Eggetarian', 'Vegan'];

const PRESET_CUISINES = ['South Indian', 'North Indian', 'Tamil', 'Chinese', 'Mediterranean', 'Mexican', 'Continental'];

/** A handful of well-known dishes per cuisine, used only to offer quick
 * like/dislike chips once a cuisine is selected - not an exhaustive food
 * database, and never a substitute for the manual tag inputs below. */
const CUISINE_FOOD_SUGGESTIONS: Record<string, string[]> = {
  'South Indian': ['Idli', 'Dosa', 'Sambar', 'Rice', 'Curd rice', 'Fish', 'Chicken'],
  Tamil: ['Idli', 'Dosa', 'Sambar', 'Rasam', 'Curd rice', 'Fish'],
  'North Indian': ['Roti', 'Paneer', 'Dal', 'Rajma', 'Paratha', 'Chicken curry'],
  Chinese: ['Noodles', 'Fried rice', 'Manchurian', 'Dumplings', 'Tofu'],
  Mediterranean: ['Hummus', 'Falafel', 'Olives', 'Grilled fish', 'Pita'],
  Mexican: ['Tacos', 'Burrito', 'Beans', 'Guacamole', 'Salsa'],
  Continental: ['Pasta', 'Salad', 'Soup', 'Sandwich', 'Steak'],
};

type MemberFormProps = {
  initial?: Omit<FamilyMember, 'id'>;
  onSave: (member: Omit<FamilyMember, 'id'>) => void;
  onCancel?: () => void;
  saveLabel?: string;
};

/** One family member's structured intake form - numeric age, a gender
 * select, diet/cuisine/food preference capture, and N/A-capable tag inputs
 * for the health fields. Shared by the Create Family wizard and Family
 * Profile editing so the two never drift apart. */
export function MemberForm({ initial, onSave, onCancel, saveLabel = 'Add member' }: MemberFormProps) {
  const [member, setMember] = useState<Omit<FamilyMember, 'id'>>(initial ?? EMPTY_MEMBER);
  const [addingOtherCuisine, setAddingOtherCuisine] = useState(false);
  const [otherCuisineDraft, setOtherCuisineDraft] = useState('');

  const canSave = member.label.trim().length > 0 && member.gender.trim().length > 0 && member.age > 0;

  function toggleCuisine(cuisine: string) {
    const has = member.preferred_cuisines.includes(cuisine);
    setMember({
      ...member,
      preferred_cuisines: has
        ? member.preferred_cuisines.filter((c) => c !== cuisine)
        : [...member.preferred_cuisines, cuisine],
    });
  }

  function addOtherCuisine() {
    const cuisine = otherCuisineDraft.trim();
    if (cuisine && !member.preferred_cuisines.includes(cuisine)) {
      setMember({ ...member, preferred_cuisines: [...member.preferred_cuisines, cuisine] });
    }
    setOtherCuisineDraft('');
    setAddingOtherCuisine(false);
  }

  // Cuisines the member has selected that aren't in our preset list (either
  // added via "Other" here, or already on a profile created before this
  // preset existed) - shown as their own removable chips so nothing typed
  // or previously saved silently disappears from view.
  const customCuisines = member.preferred_cuisines.filter((c) => !PRESET_CUISINES.includes(c));

  // Suggestion chips for the selected cuisines, deduplicated, minus
  // anything already classified as a like or dislike.
  const suggestedFoods = Array.from(
    new Set(member.preferred_cuisines.flatMap((c) => CUISINE_FOOD_SUGGESTIONS[c] ?? [])),
  ).filter((food) => !member.likes.includes(food) && !member.dislikes.includes(food));

  function markFood(food: string, verdict: 'like' | 'dislike') {
    if (verdict === 'like') {
      setMember({ ...member, likes: [...member.likes, food] });
    } else {
      setMember({ ...member, dislikes: [...member.dislikes, food] });
    }
  }

  return (
    <div className="space-y-4 rounded-lg border border-[#d7cebf] bg-white p-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label className="text-sm font-semibold" htmlFor="member-label">
            Nickname / relationship
          </label>
          <input
            id="member-label"
            value={member.label}
            onChange={(event) => setMember({ ...member, label: event.target.value })}
            placeholder="e.g. Amma, Appa, Kutty"
            className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="text-sm font-semibold" htmlFor="member-age">
            Age
          </label>
          <input
            id="member-age"
            type="number"
            min={0}
            max={120}
            value={member.age || ''}
            onChange={(event) => setMember({ ...member, age: Number(event.target.value) })}
            className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="text-sm font-semibold" htmlFor="member-gender">
            Gender
          </label>
          <select
            id="member-gender"
            value={member.gender}
            onChange={(event) => setMember({ ...member, gender: event.target.value })}
            className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
          >
            <option value="">Select...</option>
            <option value="Female">Female</option>
            <option value="Male">Male</option>
            <option value="Non-binary">Non-binary</option>
            <option value="Prefer not to say">Prefer not to say</option>
          </select>
        </div>
      </div>

      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#7c8277]">
        Food - quick structured picks, Fam Agent learns the rest over time
      </p>

      <div>
        <label className="text-sm font-semibold" htmlFor="member-diet-type">
          Diet type
        </label>
        <select
          id="member-diet-type"
          value={member.diet_type ?? ''}
          onChange={(event) => setMember({ ...member, diet_type: event.target.value || null })}
          className="mt-2 w-full max-w-xs rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm sm:w-auto"
        >
          <option value="">Not set</option>
          {DIET_TYPES.map((diet) => (
            <option key={diet} value={diet}>
              {diet}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label className="text-sm font-semibold">Preferred cuisines</label>
        <div className="mt-2 flex flex-wrap gap-2">
          {PRESET_CUISINES.map((cuisine) => {
            const selected = member.preferred_cuisines.includes(cuisine);
            return (
              <button
                key={cuisine}
                type="button"
                onClick={() => toggleCuisine(cuisine)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold ${
                  selected
                    ? 'border-[#536b45] bg-[#dfe8d2] text-[#405238]'
                    : 'border-[#d7cebf] bg-[#fbfaf7] text-[#596052]'
                }`}
              >
                {cuisine}
              </button>
            );
          })}
          {customCuisines.map((cuisine) => (
            <button
              key={cuisine}
              type="button"
              onClick={() => toggleCuisine(cuisine)}
              className="flex items-center gap-1 rounded-full border border-[#536b45] bg-[#dfe8d2] px-3 py-1 text-xs font-semibold text-[#405238]"
            >
              {cuisine}
              <span aria-hidden>&times;</span>
            </button>
          ))}
          {addingOtherCuisine ? (
            <input
              autoFocus
              value={otherCuisineDraft}
              onChange={(event) => setOtherCuisineDraft(event.target.value)}
              onKeyDown={(event) => event.key === 'Enter' && addOtherCuisine()}
              onBlur={addOtherCuisine}
              placeholder="Cuisine name"
              className="w-32 rounded-full border border-[#d7cebf] bg-white px-3 py-1 text-xs"
            />
          ) : (
            <button
              type="button"
              onClick={() => setAddingOtherCuisine(true)}
              className="rounded-full border border-dashed border-[#b9c2ac] px-3 py-1 text-xs font-semibold text-[#536b45]"
            >
              + Other
            </button>
          )}
        </div>
      </div>

      {suggestedFoods.length > 0 ? (
        <div>
          <label className="text-sm font-semibold">Quick food preferences (optional)</label>
          <p className="mt-1 text-xs text-[#7c8277]">
            Common dishes for the cuisines above - mark any you like or dislike, or skip and let Fam Agent learn
            over time.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {suggestedFoods.map((food) => (
              <span
                key={food}
                className="flex items-center gap-2 rounded-full border border-[#d7cebf] bg-[#fbfaf7] px-3 py-1 text-xs"
              >
                {food}
                <button
                  type="button"
                  onClick={() => markFood(food, 'like')}
                  className="font-semibold text-[#536b45] hover:underline"
                >
                  Like
                </button>
                <button
                  type="button"
                  onClick={() => markFood(food, 'dislike')}
                  className="font-semibold text-[#7a4938] hover:underline"
                >
                  Dislike
                </button>
              </span>
            ))}
          </div>
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        <TagInput
          label="Likes"
          values={member.likes}
          onChange={(v) => setMember({ ...member, likes: v })}
          placeholder="Add a food and press Enter"
        />
        <TagInput
          label="Dislikes"
          values={member.dislikes}
          onChange={(v) => setMember({ ...member, dislikes: v })}
          placeholder="Add a food and press Enter"
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <TagInput
          label="Foods to avoid"
          values={member.foods_to_avoid}
          onChange={(v) => setMember({ ...member, foods_to_avoid: v })}
          placeholder="e.g. Mushrooms (strong preference, not an allergy)"
        />
        <TagInput
          label="Other food notes (optional)"
          values={member.food_preferences}
          onChange={(v) => setMember({ ...member, food_preferences: v })}
          placeholder="Anything else worth knowing"
        />
      </div>

      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#7c8277]">
        Health - for personalization and shopping safety only, never medical advice
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="text-sm font-semibold" htmlFor="member-illness">
            Temporary illness
          </label>
          <input
            id="member-illness"
            value={member.temporary_illness}
            onChange={(event) => setMember({ ...member, temporary_illness: event.target.value || 'N/A' })}
            placeholder="N/A"
            className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
          />
        </div>
        <TagInput
          label="Allergies"
          values={member.allergies}
          onChange={(v) => setMember({ ...member, allergies: v.length ? v : ['N/A'] })}
          allowNA
        />
        <TagInput
          label="Medical conditions"
          values={member.medical_conditions}
          onChange={(v) => setMember({ ...member, medical_conditions: v.length ? v : ['N/A'] })}
          allowNA
        />
        <TagInput
          label="Medicine reminders"
          values={member.medicine_reminders}
          onChange={(v) => setMember({ ...member, medicine_reminders: v.length ? v : ['N/A'] })}
          allowNA
        />
      </div>

      <div className="flex justify-end gap-3">
        {onCancel ? (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-md px-4 py-2 text-sm font-semibold text-[#7c8277]"
          >
            Cancel
          </button>
        ) : null}
        <button
          type="button"
          disabled={!canSave}
          onClick={() => onSave(member)}
          className="rounded-md bg-[#536b45] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40"
        >
          {saveLabel}
        </button>
      </div>
    </div>
  );
}
