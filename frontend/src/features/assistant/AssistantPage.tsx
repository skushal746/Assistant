import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../../shared/api";
import type { ChatAnswer, ListingType, Organization } from "../../shared/types";

interface Turn {
  question: string;
  reply?: ChatAnswer;
  error?: string;
}

export function AssistantPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [listingTypes, setListingTypes] = useState<ListingType[]>([]);
  const [orgId, setOrgId] = useState("");
  const [type, setType] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.organizations().then(setOrganizations).catch(() => undefined);
    api.listingTypes().then(setListingTypes).catch(() => undefined);
  }, []);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    setQuestion("");
    setBusy(true);
    setTurns((t) => [...t, { question: text }]);
    try {
      const reply = await api.chat({
        question: text,
        organization_id: orgId ? Number(orgId) : undefined,
        listing_type: type || undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
      });
      setTurns((t) => [...t.slice(0, -1), { question: text, reply }]);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "The assistant could not answer.";
      setTurns((t) => [...t.slice(0, -1), { question: text, error: message }]);
    } finally {
      setBusy(false);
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
        <input type="number" min={0} placeholder="Max price" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} />
      </div>

      <div className="chat-log" aria-live="polite">
        {turns.map((turn, i) => (
          <div key={i}>
            <div className="bubble user">{turn.question}</div>
            {turn.reply && (
              <>
                <div className="bubble">{turn.reply.answer}</div>
                {turn.reply.sources.length > 0 && (
                  <p className="sources">
                    Sources: {turn.reply.sources.map((s) => `${s.title} (${s.organization})`).join("; ")}
                  </p>
                )}
              </>
            )}
            {turn.error && <p className="error">{turn.error}</p>}
          </div>
        ))}
        {busy && <p className="muted">Thinking…</p>}
      </div>

      <form className="toolbar" onSubmit={ask}>
        <input
          style={{ flex: 1 }}
          placeholder="Ask a question about the listings"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
        />
        <button type="submit" className="primary" disabled={busy}>Send</button>
      </form>
    </>
  );
}
