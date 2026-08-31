/**
 * Typed client for the Fam Agent backend.
 *
 * Calls the Fam Agent backend. For the public Cloud Run demo this is a
 * direct unauthenticated API call; the backend CORS policy controls which
 * browser origins can call it.
 */

const API_BASE_URL = process.env.NEXT_PUBLIC_FAM_AGENT_API_URL ?? 'http://localhost:8000';

export type FamilyMember = {
  id?: string | null;
  label: string;
  age: number;
  gender: string;
  diet_type: string | null;
  preferred_cuisines: string[];
  likes: string[];
  dislikes: string[];
  foods_to_avoid: string[];
  food_preferences: string[];
  temporary_illness: string;
  allergies: string[];
  medical_conditions: string[];
  medicine_reminders: string[];
};

export type HouseholdLocation = {
  label: string;
  address_line: string;
  city: string;
  postal_code?: string | null;
  country: string;
  latitude?: number | null;
  longitude?: number | null;
};

export type Household = {
  id: string;
  owner_user_id: string;
  location: HouseholdLocation | null;
  members: FamilyMember[];
  created_at: string;
  updated_at: string;
};

export type InventoryItem = {
  name: string;
  quantity: string;
  low_stock: boolean;
  updated_at: string;
};

export type ItemImportance = 'essential' | 'important' | 'optional';

export type ItemStatus = 'pending' | 'completed' | 'unavailable' | 'skipped';

export type RequiredItem = {
  name: string;
  quantity: string;
  reason?: string | null;
  importance: ItemImportance;
  status: ItemStatus;
};

export type MissionState =
  | 'created'
  | 'understanding'
  | 'planning'
  | 'scheduled'
  | 'monitoring'
  | 'shopping_active'
  | 'replanning'
  | 'completed'
  | 'waiting_for_user'
  | 'waiting_for_approval'
  | 'failed';

export type MissionAction = {
  id: string;
  description: string;
  tool_name: string | null;
  created_at: string;
  completed_at: string | null;
};

export type Observation = {
  id: string;
  kind: string;
  description: string;
  simulated: boolean;
  received_at: string;
};

export type ReplanEvent = {
  id: string;
  triggering_observation_id: string | null;
  reason: string;
  summary: string;
  created_at: string;
};

export type ApprovalRequirement = {
  id: string;
  description: string;
  approved: boolean;
  approved_at: string | null;
};

export type CompletionResult = {
  summary: string;
  items_fulfilled: string[];
  items_unfulfilled: string[];
  final_spend: number | null;
};

/** Gemini's distillation of a real get_weather_forecast result - never
 * persisted unless the tool was actually called and returned real data. */
export type WeatherDecision = {
  summary: string | null;
  affects_plan: boolean;
  recommended_window: string | null;
  reason: string | null;
};

/** One store from a real find_nearby_stores result - never invented. */
export type StoreRecommendation = {
  name: string;
  reason: string | null;
  distance: string | null;
  hours: string | null;
};

/** A real plan_route result - never invented. */
export type RoutePlan = {
  ordered_stops: string[];
  eta_minutes: number | null;
};

export type Mission = {
  id: string;
  household_id: string;
  original_goal: string;
  interpreted_requirements: string | null;
  pending_question: string | null;
  duration: string;
  budget: number | null;
  currency: string;
  location_context: string;
  required_items: RequiredItem[];
  priority: string;
  state: MissionState;
  current_plan: string | null;
  completed_actions: MissionAction[];
  pending_actions: MissionAction[];
  observations: Observation[];
  replanning_history: ReplanEvent[];
  approval_requirements: ApprovalRequirement[];
  completion_result: CompletionResult | null;
  // Tool-derived decision data - Gemini's distillation of what it actually
  // retrieved via tools this cycle (see backend's mission_runtime docs).
  // Every field here is either real tool/Gemini output or left empty -
  // never fabricated placeholder data, so the UI must render "not
  // available yet" rather than inventing a value when these are empty.
  family_constraints: string[];
  inventory_impact: string[];
  weather_decision: WeatherDecision | null;
  store_recommendations: StoreRecommendation[];
  route_plan: RoutePlan | null;
  shopping_window: string | null;
  decision_summary: string | null;
  cycle_count: number;
  created_at: string;
  updated_at: string;
};

export type MissionEvent = {
  id: string;
  mission_id: string;
  type: string;
  summary: string;
  created_at: string;
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      'content-type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as { detail?: string };
    throw new ApiError(res.status, body.detail ?? `Request failed with ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  createHousehold: (ownerUserId: string) =>
    request<Household>('/v1/households', {
      method: 'POST',
      body: JSON.stringify({ owner_user_id: ownerUserId }),
    }),
  getHouseholdByUser: (ownerUserId: string) =>
    request<Household>(`/v1/households/by-user/${encodeURIComponent(ownerUserId)}`),
  getHousehold: (householdId: string) => request<Household>(`/v1/households/${householdId}`),
  addMember: (householdId: string, member: Omit<FamilyMember, 'id'>) =>
    request<FamilyMember>(`/v1/households/${householdId}/members`, {
      method: 'POST',
      body: JSON.stringify(member),
    }),
  updateMember: (householdId: string, memberId: string, member: Omit<FamilyMember, 'id'>) =>
    request<FamilyMember>(`/v1/households/${householdId}/members/${memberId}`, {
      method: 'PATCH',
      body: JSON.stringify(member),
    }),
  removeMember: (householdId: string, memberId: string) =>
    request<void>(`/v1/households/${householdId}/members/${memberId}`, { method: 'DELETE' }),
  updateLocation: (householdId: string, location: HouseholdLocation) =>
    request<Household>(`/v1/households/${householdId}/location`, {
      method: 'PUT',
      body: JSON.stringify(location),
    }),
  createMission: (householdId: string, goal: string) =>
    request<Mission>('/v1/missions', {
      method: 'POST',
      body: JSON.stringify({ household_id: householdId, goal }),
    }),
  getMission: (missionId: string) => request<Mission>(`/v1/missions/${missionId}`),
  listMissionsForHousehold: (householdId: string) =>
    request<Mission[]>(`/v1/missions/by-household/${householdId}`),
  listMissionEvents: (missionId: string) => request<MissionEvent[]>(`/v1/missions/${missionId}/events`),
  answerMission: (missionId: string, answer: string) =>
    request<Mission>(`/v1/missions/${missionId}/answer`, {
      method: 'POST',
      body: JSON.stringify({ answer }),
    }),
  approveMission: (missionId: string, approvalId: string) =>
    request<Mission>(`/v1/missions/${missionId}/approve/${approvalId}`, { method: 'POST' }),
  startShopping: (missionId: string) =>
    request<Mission>(`/v1/missions/${missionId}/shopping/start`, { method: 'POST' }),
  markItemStatus: (missionId: string, itemName: string, status: ItemStatus) =>
    request<Mission>(`/v1/missions/${missionId}/shopping/items`, {
      method: 'POST',
      body: JSON.stringify({ item_name: itemName, status }),
    }),
  completeMission: (missionId: string) =>
    request<Mission>(`/v1/missions/${missionId}/complete`, { method: 'POST' }),
  listInventory: (householdId: string) => request<InventoryItem[]>(`/v1/households/${householdId}/inventory`),
  upsertInventoryItem: (householdId: string, item: Omit<InventoryItem, 'updated_at'>) =>
    request<InventoryItem>(`/v1/households/${householdId}/inventory`, {
      method: 'PUT',
      body: JSON.stringify(item),
    }),
  removeInventoryItem: (householdId: string, itemName: string) =>
    request<void>(`/v1/households/${householdId}/inventory?item_name=${encodeURIComponent(itemName)}`, {
      method: 'DELETE',
    }),
};
