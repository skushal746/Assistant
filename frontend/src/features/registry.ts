import type { ComponentType } from "react";
import { AssistantPage } from "./assistant/AssistantPage";
import { ListingsPage } from "./listings/ListingsPage";
import { OrganizationsPage } from "./organizations/OrganizationsPage";
import { SyncPage } from "./sync/SyncPage";

export interface Feature {
  id: string;
  label: string;
  Page: ComponentType;
}

// Adding a feature: create a folder under features/, then add one entry here.
export const features: Feature[] = [
  { id: "listings", label: "Listings", Page: ListingsPage },
  { id: "organizations", label: "Organizations", Page: OrganizationsPage },
  { id: "sync", label: "Sync", Page: SyncPage },
  { id: "assistant", label: "Assistant", Page: AssistantPage },
];
