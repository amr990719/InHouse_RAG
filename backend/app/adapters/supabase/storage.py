from supabase import AsyncClient

BUCKET = "documents"  # created private by schema.sql


class SupabaseFileStorage:
    def __init__(self, client: AsyncClient) -> None:
        self._bucket = client.storage.from_(BUCKET)

    async def put(self, path: str, data: bytes, content_type: str) -> None:
        await self._bucket.upload(path, data, {"content-type": content_type, "upsert": "true"})

    async def get(self, path: str) -> bytes:
        return bytes(await self._bucket.download(path))

    async def delete(self, path: str) -> None:
        await self._bucket.remove([path])
