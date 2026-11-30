// Mirrors app/schemas.py. When the API grows, these can be generated from the backend's OpenAPI schema.

export type Status = "available" | "reserved" | "unavailable";

export interface Organization {
  id: number;
  name: string;
  city: string;
  state: string;
  address: string | null;
  phone: string | null;
}

export interface OrganizationInput {
  name: string;
  city: string;
  state: string;
  address?: string | null;
  phone?: string | null;
}

export interface Listing {
  id: number;
  organization_id: number;
  organization_name: string | null;
  listing_type: string;
  reference: string;
  title: string;
  price: number | null;
  currency: string;
  status: Status;
  description: string | null;
  attributes: Record<string, unknown>;
  vector_sync_status: "pending" | "synced" | "failed";
  vector_synced_at: string | null;
}

export interface ListingInput {
  organization_id: number;
  listing_type: string;
  reference: string;
  title: string;
  price: number | null;
  currency: string;
  status: Status;
  description: string | null;
  attributes: Record<string, unknown>;
}

export interface AttributeSpec {
  name: string;
  label: string;
  kind: "text" | "long" | "number" | "choice";
  required: boolean;
  choices: string[];
}

export interface ListingType {
  key: string;
  label: string;
  price_label: string;
  attributes: AttributeSpec[];
}

export interface ListingFilters {
  organization_id?: number;
  listing_type?: string;
  status?: string;
  q?: string;
}

export interface SyncStatus {
  pending: number;
  synced: number;
  failed: number;
  vector_index_count: number;
}

export interface Source {
  listing_id: number;
  title: string;
  listing_type: string;
  organization: string;
  price: number | null;
  currency: string;
  status: string;
}

export interface ChatAnswer {
  answer: string;
  sources: Source[];
}

export interface ChatQuery {
  question: string;
  organization_id?: number;
  listing_type?: string;
  max_price?: number;
}
