import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../../shared/api";
import { Modal } from "../../shared/Modal";
import type { Organization, OrganizationInput } from "../../shared/types";

const EMPTY: OrganizationInput = { name: "", city: "", state: "", address: "", phone: "" };

export function OrganizationsPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<OrganizationInput>(EMPTY);
  const [error, setError] = useState<string | null>(null);

  function load() {
    api.organizations().then(setOrganizations).catch(() => setError("Could not load organizations."));
  }

  useEffect(load, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await api.createOrganization({ ...form, address: form.address || null, phone: form.phone || null });
      setAdding(false);
      setForm(EMPTY);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the organization.");
    }
  }

  async function remove(org: Organization) {
    if (!window.confirm(`Delete ${org.name}?`)) return;
    try {
      await api.deleteOrganization(org.id);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the organization.");
    }
  }

  const field = (key: keyof OrganizationInput, label: string, required = false) => (
    <label>
      {label}
      <input
        value={form[key] ?? ""}
        required={required}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
      />
    </label>
  );

  return (
    <>
      <div className="toolbar">
        <button className="primary" onClick={() => setAdding(true)}>Add organization</button>
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr><th>Name</th><th>City</th><th>State</th><th>Address</th><th>Phone</th><th /></tr>
        </thead>
        <tbody>
          {organizations.map((o) => (
            <tr key={o.id}>
              <td>{o.name}</td><td>{o.city}</td><td>{o.state}</td><td>{o.address}</td><td>{o.phone}</td>
              <td><button className="ghost" onClick={() => remove(o)}>Delete</button></td>
            </tr>
          ))}
        </tbody>
      </table>

      {adding && (
        <Modal title="Add organization" onClose={() => setAdding(false)}>
          <form onSubmit={save}>
            <div className="form-grid">
              {field("name", "Name", true)}
              {field("city", "City", true)}
              {field("state", "State", true)}
              {field("address", "Address")}
              {field("phone", "Phone")}
            </div>
            <div className="form-actions">
              <button type="button" onClick={() => setAdding(false)}>Cancel</button>
              <button type="submit" className="primary">Save</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
