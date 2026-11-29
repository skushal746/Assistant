from dataclasses import dataclass
from typing import Any, Optional

import chromadb

from app.embeddings import Embedder
from app.models import Vehicle


@dataclass
class SearchHit:
    vehicle_id: int
    document: str
    distance: float


def vehicle_document(v: Vehicle) -> str:
    """Natural-language text that gets embedded. Describes one vehicle in one dealership."""
    title = " ".join(str(p) for p in [v.year, v.make, v.model, v.trim] if p)
    parts = [
        f"{title} ({v.condition}, {v.body_type}) at {v.dealership_name} in {v.dealership.city}, {v.dealership.state}.",
        f"Price ${v.price_usd:,}. Mileage {v.mileage:,} miles.",
        f"Fuel: {v.fuel_type}. Transmission: {v.transmission}. Color: {v.color or 'unspecified'}.",
        f"Status: {v.status}. VIN {v.vin}.",
    ]
    if v.description:
        parts.append(v.description)
    return " ".join(parts)


def vehicle_metadata(v: Vehicle) -> dict[str, Any]:
    # Chroma metadata values must be str/int/float/bool. Keep only what filters need.
    return {
        "vehicle_id": v.id,
        "dealership_id": v.dealership_id,
        "status": v.status,
        "make": v.make,
        "model": v.model,
        "year": v.year,
        "price_usd": v.price_usd,
        "mileage": v.mileage,
        "body_type": v.body_type,
    }


def _where(conditions: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


class VehicleVectorStore:
    """ChromaDB-backed index of vehicles. One document per vehicle, id = 'vehicle-<id>'."""

    def __init__(self, path: str, collection_name: str, embedder: Embedder):
        self._client = chromadb.PersistentClient(path=path)
        self._collection = self._client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )
        self._embedder = embedder

    @staticmethod
    def _id(vehicle_id: int) -> str:
        return f"vehicle-{vehicle_id}"

    def upsert_vehicle(self, vehicle: Vehicle) -> None:
        text = vehicle_document(vehicle)
        self._collection.upsert(
            ids=[self._id(vehicle.id)],
            documents=[text],
            embeddings=self._embedder.embed([text]),
            metadatas=[vehicle_metadata(vehicle)],
        )

    def delete_vehicles(self, vehicle_ids: list[int]) -> None:
        if vehicle_ids:
            self._collection.delete(ids=[self._id(i) for i in vehicle_ids])

    def search(
        self,
        query: str,
        top_k: int,
        dealership_id: Optional[int] = None,
        max_price_usd: Optional[int] = None,
    ) -> list[SearchHit]:
        conditions: list[dict[str, Any]] = [{"status": {"$eq": "available"}}]
        if dealership_id is not None:
            conditions.append({"dealership_id": {"$eq": dealership_id}})
        if max_price_usd is not None:
            conditions.append({"price_usd": {"$lte": max_price_usd}})

        result = self._collection.query(
            query_embeddings=self._embedder.embed([query]),
            n_results=top_k,
            where=_where(conditions),
        )
        hits: list[SearchHit] = []
        for meta, doc, dist in zip(
            result["metadatas"][0], result["documents"][0], result["distances"][0]
        ):
            hits.append(SearchHit(vehicle_id=int(meta["vehicle_id"]), document=doc, distance=float(dist)))
        return hits

    def count(self) -> int:
        return self._collection.count()
