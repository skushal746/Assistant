from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Vehicle
from app.vector_store import VehicleVectorStore

SYSTEM_PROMPT = """You are a sales assistant for a group of car dealerships.
Answer the customer's question using ONLY the inventory listings provided in the context.
- If nothing in the context matches, say so plainly and suggest broadening the search. Do not invent vehicles.
- Always name the dealership, price and mileage of any vehicle you recommend.
- Keep answers short and natural, because they may be read aloud by a voice assistant."""


class NoMatchesError(Exception):
    pass


class InventoryAssistant:
    """
    Retrieval-augmented answering:
      1. Vector search (ChromaDB) finds candidate vehicles for the question.
      2. Candidates are re-loaded from MySQL, so price/status are current. Vehicles that are no longer
         available are dropped even if their vector still exists.
      3. The verified listings go into the LLM prompt together with the question.
    """

    def __init__(self, session: Session, vectors: VehicleVectorStore, llm: Any, model: str, top_k: int):
        self.session = session
        self.vectors = vectors
        self.llm = llm
        self.model = model
        self.top_k = top_k

    def retrieve(
        self,
        question: str,
        dealership_id: Optional[int] = None,
        max_price_usd: Optional[int] = None,
    ) -> list[Vehicle]:
        hits = self.vectors.search(question, self.top_k, dealership_id, max_price_usd)
        if not hits:
            return []
        ids = [h.vehicle_id for h in hits]
        rows = self.session.scalars(
            select(Vehicle)
            .options(joinedload(Vehicle.dealership))
            .where(Vehicle.id.in_(ids), Vehicle.status == "available")
        ).all()
        by_id = {v.id: v for v in rows}
        # Keep the vector ranking order.
        return [by_id[i] for i in ids if i in by_id]

    def answer(
        self,
        question: str,
        dealership_id: Optional[int] = None,
        max_price_usd: Optional[int] = None,
    ) -> tuple[str, list[Vehicle]]:
        vehicles = self.retrieve(question, dealership_id, max_price_usd)
        if not vehicles:
            return (
                "I couldn't find any available vehicles matching that. Try a different model, "
                "a higher budget, or another dealership.",
                [],
            )

        context = "\n".join(_format_listing(i + 1, v) for i, v in enumerate(vehicles))
        message = f"Inventory context:\n{context}\n\nCustomer question: {question}"
        response = self.llm.messages.create(
            model=self.model,
            max_tokens=600,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": message}],
        )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        return text, vehicles


def _format_listing(n: int, v: Vehicle) -> str:
    title = " ".join(str(p) for p in [v.year, v.make, v.model, v.trim] if p)
    return (
        f"{n}. {title} | {v.condition} {v.body_type} | ${v.price_usd:,} | {v.mileage:,} miles | "
        f"{v.color or 'color n/a'} | {v.fuel_type}, {v.transmission} | "
        f"Dealership: {v.dealership.name}, {v.dealership.city}, {v.dealership.state} | "
        f"Notes: {v.description or 'none'}"
    )
