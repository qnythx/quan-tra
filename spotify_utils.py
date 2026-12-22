"""Lấy thông tin bài hát từ link Spotify (KHÔNG phát được âm thanh Spotify trực
tiếp vì Spotify mã hóa luồng nhạc). Chỉ dùng API công khai để biết tên bài +
ca sĩ, rồi để cogs/music.py tìm và phát bài tương ứng trên YouTube.

Cần 2 biến môi trường SPOTIFY_CLIENT_ID và SPOTIFY_CLIENT_SECRET, lấy miễn phí
tại https://developer.spotify.com/dashboard (tạo 1 "App", không cần duyệt gì
thêm vì chỉ đọc dữ liệu công khai).
"""
import base64
import json
import os
import re
import time

import aiohttp

TOKEN_URL = "https://accounts.spotify.com/api/token"
API_BASE = "https://api.spotify.com/v1"

# open.spotify.com/track/<id> hoặc .../intl-vi/track/<id>..., có thể kèm ?si=...
URL_RE = re.compile(
    r"open\.spotify\.com/(?:[a-z-]+/)?(track|album|playlist|artist)/([A-Za-z0-9]+)"
)

MAX_ITEMS = 50          # giới hạn số bài lấy từ 1 album/playlist
PAGE_SIZE = 50          # Spotify cho tối đa 50-100 item/trang tùy endpoint


class SpotifyConfigError(Exception):
    """Chưa cấu hình SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET."""


class SpotifyAPIError(Exception):
    """Lỗi khi gọi API Spotify (link sai, hết hạn, bị giới hạn...)."""


def parse_url(text: str):
    """Trả về (loại, id) nếu text là link Spotify hợp lệ, None nếu không phải."""
    m = URL_RE.search(text)
    return (m.group(1), m.group(2)) if m else None


def _query(title: str, artists: list[str]) -> str:
    artist = artists[0] if artists else ""
    q = f"{artist} {title}".strip()
    return q if q else title


class SpotifyClient:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.client_id = os.environ.get("SPOTIFY_CLIENT_ID", "")
        self.client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
        self._token = None
        self._token_expiry = 0.0

    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    async def _get_token(self) -> str:
        if not self.configured():
            raise SpotifyConfigError(
                "Chưa cấu hình SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET (biến môi trường)."
            )
        if self._token and time.time() < self._token_expiry - 30:
            return self._token

        auth = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        async with self.session.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials"},
            headers={"Authorization": f"Basic {auth}"},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            if r.status != 200:
                body = (await r.text())[:150]
                raise SpotifyAPIError(f"Không lấy được access token (HTTP {r.status}): {body}")
            data = await r.json()
            self._token = data["access_token"]
            self._token_expiry = time.time() + float(data.get("expires_in", 3600))
            return self._token

    async def _get(self, path: str, params: dict | None = None) -> dict:
        token = await self._get_token()
        async with self.session.get(
            f"{API_BASE}{path}",
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            if r.status == 404:
                raise SpotifyAPIError("Không tìm thấy (link sai, bài/playlist riêng tư hoặc đã bị xóa).")
            if r.status == 429:
                wait = r.headers.get("Retry-After", "5")
                raise SpotifyAPIError(f"Spotify đang giới hạn tốc độ, thử lại sau {wait}s.")
            if r.status != 200:
                body = (await r.text())[:150]
                raise SpotifyAPIError(f"Lỗi API Spotify (HTTP {r.status}): {body}")
            return await r.json()

    async def _resolve_embed(self, kind: str, item_id: str) -> list[str]:
        """Fallback đọc trang embed công khai của Spotify (không cần API key / Premium)."""
        embed_url = f"https://open.spotify.com/embed/{kind}/{item_id}"
        headers = {"User-Agent": "Mozilla/5.0"}
        async with self.session.get(embed_url, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as r:
            if r.status != 200:
                raise SpotifyAPIError(f"Không đọc được trang Spotify công khai (HTTP {r.status}).")
            html = await r.text()

        m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
        if not m:
            raise SpotifyAPIError("Không tìm thấy dữ liệu bài hát trong trang Spotify.")
        payload = json.loads(m.group(1))
        entity = (
            payload.get("props", {})
            .get("pageProps", {})
            .get("state", {})
            .get("data", {})
            .get("entity", {})
        )
        if not entity:
            raise SpotifyAPIError("Playlist/bài hát Spotify này ở chế độ riêng tư hoặc không tồn tại.")

        if kind == "track":
            title = entity.get("name") or entity.get("title", "")
            artists = [a.get("name", "") for a in entity.get("artists", []) if a.get("name")]
            q = _query(title, artists) if artists else title
            return [q] if q else []

        queries = []
        for t in entity.get("trackList", []):
            title = (t.get("title") or "").strip()
            subtitle = (t.get("subtitle") or "").strip()
            if title:
                queries.append(f"{subtitle} {title}".strip() if subtitle else title)
            if len(queries) >= MAX_ITEMS:
                break
        return queries

    async def resolve(self, url: str) -> list[str]:
        """Trả về danh sách chuỗi tìm kiếm ('ca_sĩ tên_bài') từ 1 link Spotify."""
        parsed = parse_url(url)
        if not parsed:
            raise ValueError("Không phải link Spotify hợp lệ.")
        kind, item_id = parsed
        if not self.configured():
            return await self._resolve_embed(kind, item_id)
        try:
            if kind == "track":
                return [await self._track_query(item_id)]
            if kind == "album":
                return await self._album_queries(item_id)
            if kind == "playlist":
                return await self._playlist_queries(item_id)
            if kind == "artist":
                return await self._artist_queries(item_id)
        except SpotifyAPIError as e:
            if "403" in str(e) or "premium" in str(e).lower():
                return await self._resolve_embed(kind, item_id)
            raise
        raise ValueError(f"Loại link Spotify không hỗ trợ: {kind}")

    async def _track_query(self, track_id: str) -> str:
        data = await self._get(f"/tracks/{track_id}")
        artists = [a["name"] for a in data.get("artists", [])]
        return _query(data.get("name", ""), artists)

    async def _album_queries(self, album_id: str) -> list[str]:
        queries, offset = [], 0
        while len(queries) < MAX_ITEMS:
            data = await self._get(f"/albums/{album_id}/tracks", {"limit": PAGE_SIZE, "offset": offset})
            items = data.get("items", [])
            if not items:
                break
            for t in items:
                artists = [a["name"] for a in t.get("artists", [])]
                queries.append(_query(t.get("name", ""), artists))
                if len(queries) >= MAX_ITEMS:
                    break
            if not data.get("next"):
                break
            offset += PAGE_SIZE
        return queries

    async def _playlist_queries(self, playlist_id: str) -> list[str]:
        queries, offset = [], 0
        fields = "items(track(name,artists(name))),next"
        while len(queries) < MAX_ITEMS:
            data = await self._get(
                f"/playlists/{playlist_id}/tracks",
                {"limit": PAGE_SIZE, "offset": offset, "fields": fields},
            )
            items = data.get("items", [])
            if not items:
                break
            for it in items:
                track = it.get("track") or {}
                if not track:
                    continue  # bài bị gỡ / local file
                artists = [a["name"] for a in track.get("artists", [])]
                queries.append(_query(track.get("name", ""), artists))
                if len(queries) >= MAX_ITEMS:
                    break
            if not data.get("next"):
                break
            offset += PAGE_SIZE
        return queries

    async def _artist_queries(self, artist_id: str) -> list[str]:
        data = await self._get(f"/artists/{artist_id}/top-tracks", {"market": "US"})
        queries = []
        for t in data.get("tracks", []):
            artists = [a["name"] for a in t.get("artists", [])]
            queries.append(_query(t.get("name", ""), artists))
            if len(queries) >= MAX_ITEMS:
                break
        return queries
