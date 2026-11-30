import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../shared/api";
import { formatPrice } from "../../shared/format";
import { Modal } from "../../shared/Modal";
import type { Listing, ListingType, Organization, Status } from "../../shared/types";
import { ListingForm } from "./ListingForm";

type Editing = Listing | "new" | null;

export function ListingsPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [listingTypes, setListingTypes] = useState<ListingType[]>([]);
  const [listings, setListings] = useState<Listing[]>([]);
  const [orgId, setOrgId] = useState("");
  const [type, setType] = useState("");
  const [status, setStatus] = useState<Status | "">("");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Editing>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setListings(
        await api.listings({
          organization_id: orgId ? Number(orgId) : undefined,
          listing_type: type || undefined,
          status: status || undefined,
          q: search || undefined,
        }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load listings.");
    }
  }, [orgId, type, status, search]);

  useEffect(() => {
    api.organizations().then(setOrganizations).catch(() => setError("Could not load organizations."));
    api.listingTypes().then(setListingTypes).catch(() => setError("Could not load listing types."));
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  async function remove(listing: Listing) {
    if (!window.confirm(`Delete "${listing.title}"?`)) return;
    try {
      await api.deleteListing(listing.id);
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the listing.");
    }
  }

  return (
    <>
      <div className="toolbar">
        <select value={orgId} onChange={(e) => setOrgId(e.target.value)}>
          <option value="">All organizations</option>
          {organizations.map((o) => (
            <option key={o.id} value={o.id}>{o.name}</option>
          ))}
        </select>
        <select value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All types</option>
          {listingTypes.map((t) => (
            <option key={t.key} value={t.key}>{t.label}</option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value as Status | "")}>
          <option value="">Any status</option>
          <option value="available">Available</option>
          <option value="reserved">Reserved</option>
          <option value="unavailable">Unavailable</option>
        </select>
        <input placeholder="Search title or reference" value={search} onChange={(e) => setSearch(e.target.value)} />
        <button className="primary" onClick={() => setEditing("new")} disabled={organizations.length === 0}>
          Add listing
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr>
            <th>Organization</th><th>Type</th><th>Title</th><th>Reference</th><th>Price</th><th>Status</th><th>Index</th><th />
          </tr>
        </thead>
        <tbody>
          {listings.map((l) => (
            <tr key={l.id}>
              <td>{l.organization_name}</td>
              <td>{listingTypes.find((t) => t.key === l.listing_type)?.label ?? l.listing_type}</td>
              <td>{l.title}</td>
              <td>{l.reference}</td>
              <td>{formatPrice(l.price, l.currency)}</td>
              <td>{l.status}</td>
              <td><span className={`badge ${l.vector_sync_status}`}>{l.vector_sync_status}</span></td>
              <td>
                <button className="ghost" onClick={() => setEditing(l)}>Edit</button>
                <button className="ghost" onClick={() => remove(l)}>Delete</button>
              </td>
            </tr>
          ))}
          {listings.length === 0 && (
            <tr><td colSpan={8} className="muted">No listings match these filters.</td></tr>
          )}
        </tbody>
      </table>

      {editing && (
        <Modal title={editing === "new" ? "Add listing" : "Edit listing"} onClose={() => setEditing(null)}>
          <ListingForm
            listing={editing === "new" ? null : editing}
            organizations={organizations}
            listingTypes={listingTypes}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null);
              reload();
            }}
          />
        </Modal>
      )}
    </>
  );
}
