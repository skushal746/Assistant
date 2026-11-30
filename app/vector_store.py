from dataclasses import dataclass
from typing import Any, Optional

import chromadb

from app.embeddings import Embedder
from app.listing_types import get_listing_type
from app.models import Listing


@dataclass
class SearchHit:
    listing_id: int
    document: str
    distance: float


def listing_document(listing: Listing) -> str:
    """Natural-language text that gets embedded. Built from the listing type's attribute definitions."""
    listing_type = get_listing_type(listing.listing_type)
    org = listing.organization
    attrs = listing.attributes or {}

    parts = [f"{listing.title} ({listing_type.label}) at {org.name} in {org.city}, {org.state}."]
    if listing.price is not None:
        parts.append(f"{listing_type.price_label}: {listing.currency} {listing.price:,}.")
    details = [
        f"{spec.label}: {attrs[spec.name]}"
        for spec in listing_type.attributes
        if attrs.get(spec.name) not in (None, "")
    ]
    if details:
        parts.append("Details: " + "; ".join(details) + ".")
    parts.append(f"Status: {listing.status}. Reference: {listing.reference}.")
    if listing.description:
        parts.append(listing.description)
    return " ".join(parts)


def listing_metadata(listing: Listing) -> dict[str, Any]:
    # Chroma metadata values must be str/int/float/bool. Keep only what filters need.
    meta: dict[str, Any] = {
        "listing_id": listing.id,
        "organization_id": listing.organization_id,
        "listing_type": listing.listing_type,
        "status": listing.status,
    }
    if listing.price is not None:
        meta["price"] = int(listing.price)
    return meta


def _where(conditions: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


class ListingVectorStore:
    """ChromaDB index of listings. One document per listing, id = 'listing-<id>'."""

    def __init__(
        self,
        path: str,
        collection_name: str,
        embedder: Embedder,
        host: str = "",
        port: int = 8000,
    ):
        # host set: talk to a Chroma server over HTTP (the Docker setup). Otherwise use the embedded store at `path`.
        if host:
            self._client = chromadb.HttpClient(host=host, port=port)
        else:
            self._client = chromadb.PersistentClient(path=path)
        self._collection = self._client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )
        self._embedder = embedder

    @staticmethod
    def _id(listing_id: int) -> str:
        return f"listing-{listing_id}"

    def upsert_listing(self, listing: Listing) -> None:
        text = listing_document(listing)
        self._collection.upsert(
            ids=[self._id(listing.id)],
            documents=[text],
            embeddings=self._embedder.embed([text]),
            metadatas=[listing_metadata(listing)],
        )

    def delete_listings(self, listing_ids: list[int]) -> None:
        if listing_ids:
            self._collection.delete(ids=[self._id(i) for i in listing_ids])

    def search(
        self,
        query: str,
        top_k: int,
        organization_id: Optional[int] = None,
        listing_type: Optional[str] = None,
        max_price: Optional[int] = None,
    ) -> list[SearchHit]:
        conditions: list[dict[str, Any]] = [{"status": {"$eq": "available"}}]
        if organization_id is not None:
            conditions.append({"organization_id": {"$eq": organization_id}})
        if listing_type:
            conditions.append({"listing_type": {"$eq": listing_type}})
        if max_price is not None:
            conditions.append({"price": {"$lte": max_price}})

        result = self._collection.query(
            query_embeddings=self._embedder.embed([query]),
            n_results=top_k,
            where=_where(conditions),
        )
        hits: list[SearchHit] = []
        for meta, doc, dist in zip(result["metadatas"][0], result["documents"][0], result["distances"][0]):
            hits.append(SearchHit(listing_id=int(meta["listing_id"]), document=doc, distance=float(dist)))
        return hits

    def count(self) -> int:
        return self._collection.count()
