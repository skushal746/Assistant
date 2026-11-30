import type {
  ChatAnswer,
  ChatQuery,
  Listing,
  ListingFilters,
  ListingInput,
  ListingType,
  Organization,
  OrganizationInput,
  SyncStatus,
} from "./types";

// All calls go to /api on the same origin. nginx (Docker) or the Vite proxy (dev) forwards them to the backend.
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
  });
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // Non-JSON error body: keep the status text.
    }
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

function query(params: object): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params) as [string, string | number | undefined][]) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const api = {
  listingTypes: () => request<ListingType[]>("/listing-types"),

  organizations: () => request<Organization[]>("/organizations"),
  createOrganization: (body: OrganizationInput) => request<Organization>("/organizations", json("POST", body)),
  deleteOrganization: (id: number) => request<void>(`/organizations/${id}`, { method: "DELETE" }),

  listings: (filters: ListingFilters) => request<Listing[]>(`/listings${query(filters)}`),
  createListing: (body: ListingInput) => request<Listing>("/listings", json("POST", body)),
  updateListing: (id: number, body: Partial<ListingInput>) => request<Listing>(`/listings/${id}`, json("PUT", body)),
  deleteListing: (id: number) => request<void>(`/listings/${id}`, { method: "DELETE" }),

  syncStatus: () => request<SyncStatus>("/sync/status"),
  resync: () => request<Record<string, number>>("/sync/resync", { method: "POST" }),

  chat: (body: ChatQuery) => request<ChatAnswer>("/chat", json("POST", body)),
};
