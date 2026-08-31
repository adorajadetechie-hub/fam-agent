'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { MemberForm } from '../components/MemberForm';
import { api, ApiError, type FamilyMember, type Household, type HouseholdLocation, type InventoryItem } from '../lib/api';
import { getOrCreateUserId } from '../lib/identity';

/** Family Profile: view the real saved household, add/edit/remove members,
 * update location. No account-management overbuild - just what's needed to
 * keep the household Fam Agent already has current. */
export default function FamilyProfilePage() {
  const router = useRouter();
  const [household, setHousehold] = useState<Household | null>(null);
  const [loading, setLoading] = useState(true);
  const [editingMemberId, setEditingMemberId] = useState<string | null | 'new'>(null);
  const [editingLocation, setEditingLocation] = useState(false);
  const [locationDraft, setLocationDraft] = useState<HouseholdLocation | null>(null);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [itemDraft, setItemDraft] = useState({ name: '', quantity: '', low_stock: false });

  useEffect(() => {
    const userId = getOrCreateUserId();
    api
      .getHouseholdByUser(userId)
      .then(setHousehold)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) {
          router.push('/family/new');
          return;
        }
      })
      .finally(() => setLoading(false));
  }, [router]);

  useEffect(() => {
    if (!household) return;
    api.listInventory(household.id).then(setInventory).catch(() => {});
    // Only reload when the household itself changes, not on every field edit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [household?.id]);

  async function refresh() {
    if (!household) return;
    setHousehold(await api.getHousehold(household.id));
  }

  async function saveMember(member: Omit<FamilyMember, 'id'>) {
    if (!household) return;
    if (editingMemberId && editingMemberId !== 'new') {
      await api.updateMember(household.id, editingMemberId, member);
    } else {
      await api.addMember(household.id, member);
    }
    setEditingMemberId(null);
    await refresh();
  }

  async function removeMember(memberId: string | null | undefined) {
    if (!household || !memberId) return;
    await api.removeMember(household.id, memberId);
    await refresh();
  }

  async function saveLocation() {
    if (!household || !locationDraft) return;
    await api.updateLocation(household.id, locationDraft);
    setEditingLocation(false);
    await refresh();
  }

  async function refreshInventory() {
    if (!household) return;
    setInventory(await api.listInventory(household.id));
  }

  async function saveInventoryItem() {
    if (!household || !itemDraft.name.trim()) return;
    await api.upsertInventoryItem(household.id, {
      name: itemDraft.name.trim(),
      quantity: itemDraft.quantity.trim() || 'N/A',
      low_stock: itemDraft.low_stock,
    });
    setItemDraft({ name: '', quantity: '', low_stock: false });
    await refreshInventory();
  }

  async function removeInventoryItem(name: string) {
    if (!household) return;
    await api.removeInventoryItem(household.id, name);
    await refreshInventory();
  }

  if (loading) {
    return <main className="min-h-screen bg-[#f7f4ee] px-8 py-8 text-[#20231f]">Loading your household...</main>;
  }
  if (!household) return null;

  const editingMember =
    editingMemberId === 'new'
      ? undefined
      : editingMemberId
        ? household.members.find((m) => m.id === editingMemberId)
        : undefined;

  return (
    <main className="min-h-screen bg-[#f7f4ee] px-5 py-8 text-[#20231f] sm:px-8">
      <div className="mx-auto max-w-3xl">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-semibold uppercase tracking-[0.12em] text-[#5f6f52]">Family profile</p>
            <h1 className="mt-2 text-3xl font-semibold">Your household</h1>
          </div>
          <Link href="/" className="text-sm font-semibold text-[#536b45]">
            &larr; Back to Fam Agent
          </Link>
        </div>

        <section className="mt-6 space-y-4">
          <div>
            <h2 className="text-lg font-semibold">Family members</h2>
            <p className="mt-1 text-xs text-[#7c8277]">
              Add, edit, or remove anyone in your household - Fam Agent uses this profile for
              every mission, including allergies and dietary needs.
            </p>
          </div>
          {household.members.map((member) => (
            <div key={member.id} className="rounded-lg border border-[#ded7ca] bg-white p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="font-semibold">{member.label}</h3>
                  <p className="text-sm text-[#6a7065]">
                    {member.age} years - {member.gender}
                  </p>
                  <p className="mt-2 text-sm text-[#4f554c]">
                    Likes {member.likes.join(', ') || 'N/A'}. Avoids {member.dislikes.join(', ') || 'N/A'}.
                  </p>
                  <p className="mt-1 text-sm font-medium text-[#7a4938]">
                    Allergies: {member.allergies.join(', ')} - Conditions: {member.medical_conditions.join(', ')}
                  </p>
                </div>
                <div className="flex shrink-0 gap-3 text-sm font-semibold">
                  <button onClick={() => setEditingMemberId(member.id ?? null)} className="text-[#536b45]">
                    Edit
                  </button>
                  <button onClick={() => removeMember(member.id)} className="text-[#7a4938]">
                    Remove
                  </button>
                </div>
              </div>
              {editingMemberId === member.id ? (
                <div className="mt-4">
                  <MemberForm
                    initial={editingMember}
                    onSave={saveMember}
                    onCancel={() => setEditingMemberId(null)}
                    saveLabel="Save changes"
                  />
                </div>
              ) : null}
            </div>
          ))}

          {editingMemberId === 'new' ? (
            <MemberForm onSave={saveMember} onCancel={() => setEditingMemberId(null)} />
          ) : (
            <button
              type="button"
              onClick={() => setEditingMemberId('new')}
              className="w-full rounded-lg border border-dashed border-[#b9c2ac] px-4 py-3 text-sm font-semibold text-[#536b45]"
            >
              + Add family member
            </button>
          )}
        </section>

        <section className="mt-6 rounded-lg border border-[#d7cebf] bg-white p-4">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">Location</h2>
            <button
              type="button"
              onClick={() => {
                setLocationDraft(
                  household.location ?? { label: 'Home', address_line: '', city: '', postal_code: '', country: 'IN' },
                );
                setEditingLocation(true);
              }}
              className="text-sm font-semibold text-[#536b45]"
            >
              {household.location ? 'Edit' : 'Set location'}
            </button>
          </div>

          {editingLocation && locationDraft ? (
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label className="text-sm font-semibold">Address</label>
                <input
                  value={locationDraft.address_line}
                  onChange={(event) => setLocationDraft({ ...locationDraft, address_line: event.target.value })}
                  className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="text-sm font-semibold">City</label>
                <input
                  value={locationDraft.city}
                  onChange={(event) => setLocationDraft({ ...locationDraft, city: event.target.value })}
                  className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
                />
              </div>
              <div className="sm:col-span-2 flex justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setEditingLocation(false)}
                  className="rounded-md px-4 py-2 text-sm font-semibold text-[#7c8277]"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={saveLocation}
                  className="rounded-md bg-[#536b45] px-4 py-2 text-sm font-semibold text-white"
                >
                  Save
                </button>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-sm text-[#4f554c]">
              {household.location ? `${household.location.address_line}, ${household.location.city}` : 'Not set yet'}
            </p>
          )}
        </section>

        <section className="mt-6 rounded-lg border border-[#d7cebf] bg-white p-4">
          <h2 className="font-semibold">Inventory</h2>
          <p className="mt-1 text-xs text-[#7c8277]">
            What Fam Agent checks before asking about pantry/medicine items you already have at home.
          </p>

          {inventory.length === 0 ? (
            <p className="mt-3 text-sm text-[#7c8277]">Nothing tracked yet.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {inventory.map((item) => (
                <li
                  key={item.name}
                  className="flex items-center justify-between gap-3 rounded-md bg-[#fbfaf7] px-3 py-2 text-sm"
                >
                  <div>
                    <span className="font-medium">{item.name}</span>
                    <span className="ml-2 text-[#7c8277]">{item.quantity}</span>
                    {item.low_stock ? (
                      <span className="ml-2 rounded-full bg-[#fdecea] px-2 py-0.5 text-xs font-semibold text-[#7a4938]">
                        Low stock
                      </span>
                    ) : null}
                  </div>
                  <div className="flex shrink-0 gap-3 text-sm font-semibold">
                    <button
                      type="button"
                      onClick={() => setItemDraft({ name: item.name, quantity: item.quantity, low_stock: item.low_stock })}
                      className="text-[#536b45]"
                    >
                      Edit
                    </button>
                    <button type="button" onClick={() => removeInventoryItem(item.name)} className="text-[#7a4938]">
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <div className="mt-4 grid gap-3 sm:grid-cols-[2fr_1fr_auto_auto] sm:items-end">
            <div>
              <label className="text-sm font-semibold" htmlFor="inventory-name">
                Item
              </label>
              <input
                id="inventory-name"
                value={itemDraft.name}
                onChange={(event) => setItemDraft({ ...itemDraft, name: event.target.value })}
                placeholder="e.g. Milk"
                className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="text-sm font-semibold" htmlFor="inventory-quantity">
                Quantity
              </label>
              <input
                id="inventory-quantity"
                value={itemDraft.quantity}
                onChange={(event) => setItemDraft({ ...itemDraft, quantity: event.target.value })}
                placeholder="e.g. 1 liter"
                className="mt-2 w-full rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2 text-sm"
              />
            </div>
            <label className="flex items-center gap-2 pb-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={itemDraft.low_stock}
                onChange={(event) => setItemDraft({ ...itemDraft, low_stock: event.target.checked })}
              />
              Low stock
            </label>
            <button
              type="button"
              disabled={!itemDraft.name.trim()}
              onClick={saveInventoryItem}
              className="rounded-md bg-[#536b45] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40"
            >
              Add / update
            </button>
          </div>
        </section>
      </div>
    </main>
  );
}
