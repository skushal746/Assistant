from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.listing_types import get_listing_type
from app.models import Listing
from app.vector_store import ListingVectorStore


class ListingAssistant:
    """
    Retrieval-augmented answering, for any kind of listing:
      1. Vector search (ChromaDB) finds candidate listings for the question.
      2. Candidates are re-loaded from MySQL, so price and status are current. Listings that are
         no longer available are dropped even if their vector still exists.
      3. The verified listings go into the LLM prompt together with the question.
    """

    def __init__(
        self,
        session: Session,
        vectors: ListingVectorStore,
        llm: Any,
        model: str,
        top_k: int,
        assistant_name: str = "Assistant",
        domain_hint: str = "",
    ):
        self.session = session
        self.vectors = vectors
        self.llm = llm
        self.model = model
        self.top_k = top_k
        self.assistant_name = assistant_name
        self.domain_hint = domain_hint

    def system_prompt(self) -> str:
        domain = f" {self.domain_hint}" if self.domain_hint else ""
        return (
            f"You are {self.assistant_name}, an assistant that answers questions about available listings.{domain}\n"
            "Answer the user's question using ONLY the listings provided in the context.\n"
            "- If nothing in the context matches, say so plainly and suggest broadening the search. "
            "Do not invent listings.\n"
            "- Name the organization, price and key details of any listing you recommend.\n"
            "- Keep answers short and natural, because they may be read aloud by a voice assistant."
        )

    def retrieve(
        self,
        question: str,
        organization_id: Optional[int] = None,
        listing_type: Optional[str] = None,
        max_price: Optional[int] = None,
    ) -> list[Listing]:
        hits = self.vectors.search(question, self.top_k, organization_id, listing_type, max_price)
        if not hits:
            return []
        ids = [h.listing_id for h in hits]
        rows = self.session.scalars(
            select(Listing)
            .options(joinedload(Listing.organization))
            .where(Listing.id.in_(ids), Listing.status == "available")
        ).all()
        by_id = {listing.id: listing for listing in rows}
        # Keep the vector ranking order.
        return [by_id[i] for i in ids if i in by_id]

    def answer(
        self,
        question: str,
        organization_id: Optional[int] = None,
        listing_type: Optional[str] = None,
        max_price: Optional[int] = None,
    ) -> tuple[str, list[Listing]]:
        listings = self.retrieve(question, organization_id, listing_type, max_price)
        if not listings:
            return (
                "I couldn't find any available listings matching that. Try different wording, "
                "a higher budget, or another organization.",
                [],
            )

        context = "\n".join(_format_listing(i + 1, listing) for i, listing in enumerate(listings))
        message = f"Listings context:\n{context}\n\nUser question: {question}"
        response = self.llm.messages.create(
            model=self.model,
            max_tokens=600,
            system=self.system_prompt(),
            messages=[{"role": "user", "content": message}],
        )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        return text, listings


def _format_listing(n: int, listing: Listing) -> str:
    listing_type = get_listing_type(listing.listing_type)
    attrs = listing.attributes or {}
    details = "; ".join(
        f"{spec.label}: {attrs[spec.name]}" for spec in listing_type.attributes if attrs.get(spec.name) not in (None, "")
    )
    price = (
        f"{listing_type.price_label}: {listing.currency} {listing.price:,}"
        if listing.price is not None
        else "Price: not listed"
    )
    org = listing.organization
    return (
        f"{n}. {listing.title} ({listing_type.label}) | {price} | {details or 'no extra details'} | "
        f"{org.name}, {org.city}, {org.state} | Notes: {listing.description or 'none'}"
    )
