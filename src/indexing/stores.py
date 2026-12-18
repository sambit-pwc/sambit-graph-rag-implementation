"""Step 6: persistence. Local adapters (used here) + Azure adapters (UNTESTED: no Azure
access in this environment). Cosmos access is always partition-scoped by tenant id."""
from __future__ import annotations

import json
import threading
from pathlib import Path


class LocalBlobStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def put(self, tenant: str, name: str, data: bytes | str) -> None:
        p = self.root / tenant / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)

    def get(self, tenant: str, name: str) -> bytes:
        return (self.root / tenant / name).read_bytes()

    def list(self, tenant: str) -> list[str]:
        d = self.root / tenant
        return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()) if d.exists() else []


class LocalCosmosStore:
    """Mimics Cosmos semantics: container + partition key (tenant_id) + point reads."""
    def __init__(self, root: Path):
        self.root = Path(root)
        self._lock = threading.Lock()

    def _path(self, container: str, tenant: str) -> Path:
        if not tenant:
            raise ValueError("partition key hospital_tenant_id is required")
        return self.root / container / f"{tenant}.json"

    def replace_partition(self, container: str, tenant: str, items: list[dict]) -> None:
        for it in items:
            it["hospital_tenant_id"] = tenant
        p = self._path(container, tenant)
        p.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            p.write_text(json.dumps({it["id"]: it for it in items}), encoding="utf-8")

    def query_partition(self, container: str, tenant: str) -> list[dict]:
        p = self._path(container, tenant)
        return list(json.loads(p.read_text(encoding="utf-8")).values()) if p.exists() else []

    def point_read(self, container: str, tenant: str, item_id: str) -> dict | None:
        p = self._path(container, tenant)
        return json.loads(p.read_text(encoding="utf-8")).get(item_id) if p.exists() else None


class AzureBlobStore:  # pragma: no cover - requires Azure
    def __init__(self, conn_str: str, container: str = "clinical-docs"):
        from azure.storage.blob import BlobServiceClient
        self.c = BlobServiceClient.from_connection_string(conn_str).get_container_client(container)

    def put(self, tenant, name, data):
        self.c.upload_blob(f"{tenant}/{name}", data, overwrite=True)

    def get(self, tenant, name):
        return self.c.download_blob(f"{tenant}/{name}").readall()

    def list(self, tenant):
        return [b.name[len(tenant) + 1:] for b in self.c.list_blobs(name_starts_with=f"{tenant}/")]


class AzureCosmosStore:  # pragma: no cover - requires Azure
    def __init__(self, endpoint: str, key: str, db: str = "graphrag"):
        from azure.cosmos import CosmosClient, PartitionKey
        self.db = CosmosClient(endpoint, key).create_database_if_not_exists(db)
        self._pk = PartitionKey(path="/hospital_tenant_id")
        self._cache = {}

    def _c(self, name):
        if name not in self._cache:
            self._cache[name] = self.db.create_container_if_not_exists(name, partition_key=self._pk)
        return self._cache[name]

    def replace_partition(self, container, tenant, items):
        c = self._c(container)
        for it in items:
            it["hospital_tenant_id"] = tenant
            c.upsert_item(it)

    def query_partition(self, container, tenant):
        return list(self._c(container).query_items("SELECT * FROM c", partition_key=tenant))

    def point_read(self, container, tenant, item_id):
        return self._c(container).read_item(item_id, partition_key=tenant)


def get_stores(settings):
    if settings.storage_backend == "azure":  # pragma: no cover
        import os
        return (AzureBlobStore(os.environ["AZURE_STORAGE_CONNECTION_STRING"]),
                AzureCosmosStore(os.environ["COSMOS_ENDPOINT"], os.environ["COSMOS_KEY"]))
    return LocalBlobStore(settings.index_dir / "_blob"), LocalCosmosStore(settings.index_dir / "_cosmos")
