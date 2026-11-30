import { useState, type FormEvent } from "react";
import { api, ApiError } from "../../shared/api";
import type { Listing, ListingInput, ListingType, Organization, Status } from "../../shared/types";

interface ListingFormProps {
  listing: Listing | null;
  organizations: Organization[];
  listingTypes: ListingType[];
  onSaved: () => void;
  onCancel: () => void;
}

const STATUSES: Status[] = ["available", "reserved", "unavailable"];

export function ListingForm({ listing, organizations, listingTypes, onSaved, onCancel }: ListingFormProps) {
  const [organizationId, setOrganizationId] = useState(listing?.organization_id ?? organizations[0]?.id ?? 0);
  const [listingType, setListingType] = useState(listing?.listing_type ?? listingTypes[0]?.key ?? "generic");
  const [reference, setReference] = useState(listing?.reference ?? "");
  const [title, setTitle] = useState(listing?.title ?? "");
  const [price, setPrice] = useState(listing?.price?.toString() ?? "");
  const [currency, setCurrency] = useState(listing?.currency ?? "USD");
  const [status, setStatus] = useState<Status>(listing?.status ?? "available");
  const [description, setDescription] = useState(listing?.description ?? "");
  const [attributes, setAttributes] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(listing?.attributes ?? {}).map(([k, v]) => [k, v == null ? "" : String(v)]),
    ),
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const spec = listingTypes.find((t) => t.key === listingType);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    const body: ListingInput = {
      organization_id: organizationId,
      listing_type: listingType,
      reference,
      title,
      price: price === "" ? null : Number(price),
      currency,
      status,
      description: description || null,
      attributes: Object.fromEntries(
        Object.entries(attributes)
          .filter(([, v]) => v !== "")
          .map(([k, v]) => [k, spec?.attributes.find((a) => a.name === k)?.kind === "number" ? Number(v) : v]),
      ),
    };
    try {
      if (listing) await api.updateListing(listing.id, body);
      else await api.createListing(body);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the listing.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <div className="form-grid">
        <label>
          Organization
          <select value={organizationId} onChange={(e) => setOrganizationId(Number(e.target.value))} required>
            {organizations.map((o) => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </select>
        </label>
        <label>
          Type
          <select value={listingType} onChange={(e) => setListingType(e.target.value)}>
            {listingTypes.map((t) => (
              <option key={t.key} value={t.key}>{t.label}</option>
            ))}
          </select>
        </label>
        <label>
          Reference
          <input value={reference} onChange={(e) => setReference(e.target.value)} required maxLength={64} />
        </label>
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
        </label>
        <label>
          {spec?.price_label ?? "Price"}
          <input type="number" min={0} value={price} onChange={(e) => setPrice(e.target.value)} />
        </label>
        <label>
          Currency
          <input value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} maxLength={3} minLength={3} required />
        </label>
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as Status)}>
            {STATUSES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </label>
        {spec?.attributes.map((a) => {
          const value = attributes[a.name] ?? "";
          const set = (v: string) => setAttributes({ ...attributes, [a.name]: v });
          const wide = a.kind === "long";
          return (
            <label key={a.name} className={wide ? "wide" : undefined}>
              {a.label}
              {a.kind === "choice" ? (
                <select value={value} onChange={(e) => set(e.target.value)} required={a.required}>
                  <option value="">—</option>
                  {a.choices.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              ) : a.kind === "long" ? (
                <textarea rows={3} value={value} onChange={(e) => set(e.target.value)} required={a.required} />
              ) : (
                <input
                  type={a.kind === "number" ? "number" : "text"}
                  value={value}
                  onChange={(e) => set(e.target.value)}
                  required={a.required}
                />
              )}
            </label>
          );
        })}
        <label className="wide">
          Description
          <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="form-actions">
        <button type="button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary" disabled={saving}>{saving ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}
