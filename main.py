import asyncio
import hashlib
import json
import mimetypes
import pathlib
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Optional

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

API_BASE = "https://bestdori.com"
ASSET_BASE = "https://bestdori.com"
TIMEOUT = 15
DEFAULT_SERVER = "cn"
SERVER_INDEX = {"jp": 0, "cn": 3}
VALID_SERVERS = set(SERVER_INDEX)

_COMICS_CACHE: Optional[dict[str, Any]] = None
_BANDS_CACHE: Optional[dict[str, Any]] = None
_CHARACTERS_CACHE: Optional[dict[str, Any]] = None


def _normalize_server(server: Any) -> str:
    candidate = str(server).strip().lower() if server is not None else DEFAULT_SERVER
    return candidate if candidate in VALID_SERVERS else DEFAULT_SERVER


def _is_server_token(value: Any) -> bool:
    return str(value).strip().lower() in VALID_SERVERS


def _server_index(server: Any) -> int:
    return SERVER_INDEX[_normalize_server(server)]


def _pick_for_server(value: Any, server: Any, default: Any = None) -> Any:
    if value in (None, "", [], {}):
        return default

    if isinstance(value, (str, int, float)):
        return value

    if isinstance(value, dict):
        order = (_normalize_server(server), "cn", "jp")
        for key in order:
            candidate = value.get(key)
            if candidate not in (None, "", [], {}):
                return candidate
        return default

    if isinstance(value, list):
        index = _server_index(server)
        if index < len(value) and value[index] not in (None, "", [], {}):
            return value[index]
        for item in value:
            if item not in (None, "", [], {}):
                return item
        return default

    return default


def _as_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
    return None


def _text(value: Any, server: Any = DEFAULT_SERVER, default: str = "未知") -> str:
    picked = _pick_for_server(value, server, default=default)
    if picked in (None, "", [], {}):
        return default
    if isinstance(picked, (int, float)):
        if isinstance(picked, float) and picked.is_integer():
            return str(int(picked))
        return str(picked)
    return str(picked)


def _number(value: Any, server: Any = DEFAULT_SERVER, default: str = "未知") -> str:
    picked = _pick_for_server(value, server, default=default)
    if picked in (None, "", [], {}):
        return default
    if isinstance(picked, (int, float)):
        if isinstance(picked, float) and picked.is_integer():
            return str(int(picked))
        return str(picked)
    try:
        return str(int(picked))
    except Exception:
        return str(picked)


def _format_timestamp(value: Any, server: Any = DEFAULT_SERVER) -> str:
    picked = _pick_for_server(value, server, default=None)
    if picked in (None, "", [], {}):
        return "未知"

    parsed = _as_int(picked)
    if parsed is not None:
        ts = float(parsed)
        if ts > 10**10:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return str(parsed)

    return str(picked)


def _format_server_mapping(value: Any, server: Any, default: str = "未知") -> str:
    if value in (None, "", [], {}):
        return default
    if isinstance(value, dict):
        picked = _pick_for_server(value, server, default=None)
        return _format_timestamp(picked, server=server) if picked not in (None, "", [], {}) else default
    if isinstance(value, list):
        index = _server_index(server)
        if index < len(value) and value[index] not in (None, "", [], {}):
            return _format_timestamp(value[index], server=server)
        return default
    return _format_timestamp(value, server=server)


def _format_percent(value: Any) -> str:
    if value in (None, "", [], {}):
        return "未知"
    parsed = _as_int(value)
    if parsed is not None:
        return f"{parsed}%"
    return f"{value}%"


def _request_json(path: str, params: Optional[dict[str, Any]] = None) -> Any:
    query = urllib.parse.urlencode(params or {}, doseq=True)
    url = f"{API_BASE}{path}"
    if query:
        url = f"{url}?{query}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AstrBot-Bestdori-Helper/4.0",
            "Accept": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:200]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"网络请求失败：{exc.reason}") from exc


def _download_image(url: str, prefix: str) -> str:
    if not url:
        return ""

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AstrBot-Bestdori-Helper/4.0",
            "Accept": "image/*,*/*;q=0.8",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read()
            content_type = resp.headers.get_content_type() if hasattr(resp.headers, "get_content_type") else ""
    except Exception as exc:
        logger.warning(f"Image download failed for {url}: {exc}")
        return ""

    if not content_type.startswith("image/"):
        logger.warning(f"Skip non-image content for {url}: {content_type}")
        return ""

    ext = mimetypes.guess_extension(content_type or "") or pathlib.Path(urllib.parse.urlparse(url).path).suffix or ".png"
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    temp_dir = pathlib.Path(tempfile.gettempdir()) / "astrbot_bestdori_helper"
    temp_dir.mkdir(parents=True, exist_ok=True)
    file_path = temp_dir / f"{prefix}_{digest}{ext}"

    try:
        file_path.write_bytes(data)
        return str(file_path)
    except Exception as exc:
        logger.warning(f"Write image file failed for {url}: {exc}")
        return ""


def _download_first_working_image(urls: list[str], prefix: str) -> str:
    for url in urls:
        path = _download_image(url, prefix)
        if path:
            return path
    return ""


def _song_cover_index(song_id: int) -> int:
    return ((song_id + 9) // 10) * 10


def _song_cover_candidates(server: str, song_id: int, jacket_images: Any) -> list[str]:
    server = _normalize_server(server)
    index = _song_cover_index(song_id)

    tokens: list[str] = []
    if isinstance(jacket_images, list):
        for raw in jacket_images:
            if isinstance(raw, str) and raw.strip():
                tokens.append(raw.strip())
    elif isinstance(jacket_images, str) and jacket_images.strip():
        tokens.append(jacket_images.strip())

    if not tokens:
        tokens.append(f"{song_id:03d}")

    candidates: list[str] = []
    for token in tokens:
        if token.startswith(("http://", "https://")):
            candidates.append(token)
            continue
        if token.startswith("/"):
            candidates.append(f"{ASSET_BASE}{token}")
            continue
        candidates.append(
            f"{ASSET_BASE}/assets/{server}/musicjacket/"
            f"musicjacket{index:>02d}_rip/"
            f"assets-star-forassetbundle-startapp-musicjacket-musicjacket{index:>02d}-{token}-jacket.png"
        )

    unique: list[str] = []
    seen: set[str] = set()
    for url in candidates:
        if url not in seen:
            seen.add(url)
            unique.append(url)
    return unique


def _resolve_server_and_id(first: Any, second: Any = None) -> tuple[str, int]:
    if second is None:
        value = _as_int(first)
        if value is None:
            raise ValueError("ID 必须是数字")
        return DEFAULT_SERVER, value

    if _is_server_token(first):
        value = _as_int(second)
        if value is None:
            raise ValueError("ID 必须是数字")
        return _normalize_server(first), value

    value = _as_int(first)
    if value is not None:
        return DEFAULT_SERVER, value
    raise ValueError("服务器只能是 cn / jp")


def _get_card(card_id: int) -> dict[str, Any]:
    data = _request_json(f"/api/cards/{card_id}.json")
    if not isinstance(data, dict):
        raise ValueError("卡牌接口返回格式异常")
    return data


def _get_character(character_id: int) -> dict[str, Any]:
    data = _request_json(f"/api/characters/{character_id}.json")
    if not isinstance(data, dict):
        raise ValueError("角色接口返回格式异常")
    return data


def _get_event(event_id: int) -> dict[str, Any]:
    data = _request_json(f"/api/events/{event_id}.json")
    if not isinstance(data, dict):
        raise ValueError("活动接口返回格式异常")
    return data


def _get_song(song_id: int) -> dict[str, Any]:
    data = _request_json(f"/api/songs/{song_id}.json")
    if not isinstance(data, dict):
        raise ValueError("歌曲接口返回格式异常")
    return data


def _get_comics_all() -> dict[str, Any]:
    global _COMICS_CACHE
    if _COMICS_CACHE is None:
        data = _request_json("/api/comics/all.5.json")
        if not isinstance(data, dict):
            raise ValueError("漫画接口返回格式异常")
        _COMICS_CACHE = data
    return _COMICS_CACHE


def _get_bands_all() -> dict[str, Any]:
    global _BANDS_CACHE
    if _BANDS_CACHE is None:
        data = _request_json("/api/bands/all.1.json")
        if not isinstance(data, dict):
            raise ValueError("乐队接口返回格式异常")
        _BANDS_CACHE = data
    return _BANDS_CACHE


def _get_characters_all() -> dict[str, Any]:
    global _CHARACTERS_CACHE
    if _CHARACTERS_CACHE is None:
        data = _request_json("/api/characters/all.5.json")
        if not isinstance(data, dict):
            raise ValueError("角色列表接口返回格式异常")
        _CHARACTERS_CACHE = data
    return _CHARACTERS_CACHE


def _character_summary_for_id(character_id: Any) -> Optional[dict[str, Any]]:
    parsed = _as_int(character_id)
    if parsed is None:
        return None

    try:
        characters = _get_characters_all()
    except Exception as exc:
        logger.warning(f"Failed to load characters data: {exc}")
        return None

    summary = characters.get(str(parsed))
    return summary if isinstance(summary, dict) else None


def _character_name_for_id(character_id: Any, server: str = DEFAULT_SERVER) -> str:
    summary = _character_summary_for_id(character_id)
    if not summary:
        return "未知"

    name = summary.get("characterName") or summary.get("name") or summary.get("nickname")
    if isinstance(name, (list, dict, str, int, float)):
        text = _text(name, server)
        if text != "未知":
            return text

    first_name = summary.get("firstName") or summary.get("first_name")
    last_name = summary.get("lastName") or summary.get("last_name")
    if first_name or last_name:
        full_name = f"{_text(last_name, server, default='')}{_text(first_name, server, default='')}"
        if full_name.strip():
            return full_name.strip()

    return "未知"


def _character_band_id_for_id(character_id: Any) -> Optional[int]:
    summary = _character_summary_for_id(character_id)
    if not summary:
        return None
    return _as_int(summary.get("bandId") or summary.get("band_id"))


def _band_name_for_id(band_id: Any, server: str) -> str:
    parsed = _as_int(band_id)
    if parsed is None:
        return "未知"

    try:
        bands = _get_bands_all()
    except Exception as exc:
        logger.warning(f"Failed to load bands data: {exc}")
        return "未知"

    band = bands.get(str(parsed))
    if not isinstance(band, dict):
        return "未知"

    name = band.get("bandName")
    if isinstance(name, (list, dict, str, int, float)):
        return _text(name, server)
    return "未知"


def _band_name_for_character_id(character_id: Any, server: str) -> str:
    band_id = _character_band_id_for_id(character_id)
    if band_id is None:
        return "未知"
    return _band_name_for_id(band_id, server)


def _character_profile(data: dict[str, Any]) -> dict[str, Any]:
    profile = data.get("profile")
    if isinstance(profile, dict):
        return profile
    info = data.get("info")
    if isinstance(info, dict):
        nested = info.get("profile")
        if isinstance(nested, dict):
            return nested
    return {}


def _character_profile_field(data: dict[str, Any], server: str, *keys: str) -> str:
    profile = _character_profile(data)
    for source in (profile, data):
        for key in keys:
            value = source.get(key)
            if value not in (None, "", [], {}):
                return _text(value, server)
    return "未知"


def _character_profile_timestamp(data: dict[str, Any], server: str, *keys: str) -> str:
    profile = _character_profile(data)
    for source in (profile, data):
        for key in keys:
            value = source.get(key)
            if value not in (None, "", [], {}):
                return _format_timestamp(value, server)
    return "未知"


def _character_birthday_display(data: dict[str, Any], server: str) -> str:
    profile = _character_profile(data)
    raw_value = None
    for source in (profile, data):
        for key in ("birthday", "birthDay", "birth_date", "birthDate"):
            value = source.get(key)
            if value not in (None, "", [], {}):
                raw_value = value
                break
        if raw_value is not None:
            break

    if raw_value is None:
        return "未知"

    parsed = _as_int(raw_value)
    if parsed is None:
        return _text(raw_value, server)

    ts = float(parsed)
    if ts > 10**10:
        ts /= 1000.0

    try:
        dt = datetime.fromtimestamp(ts)
        if dt.hour == 23 and dt.minute == 0 and dt.second == 0:
            dt = dt + timedelta(days=1)
        return dt.strftime("%m-%d")
    except Exception:
        return str(raw_value)


def _get_comic(comic_id: int) -> dict[str, Any]:
    data = _get_comics_all()
    comic = data.get(str(comic_id))
    if not isinstance(comic, dict):
        raise ValueError(f"找不到漫画 ID：{comic_id}")
    return comic


def _character_icon_url(character_id: int) -> str:
    return f"{ASSET_BASE}/res/icon/chara_icon_{character_id}.png"


def _card_image_urls(server: str, data: dict[str, Any]) -> tuple[str, str]:
    resource_set = _text(data.get("resourceSetName") or data.get("resource_set_name"), server)
    base = f"{ASSET_BASE}/assets/{_normalize_server(server)}/characters/resourceset/{resource_set}_rip"
    return (
        f"{base}/card_normal.png",
        f"{base}/card_after_training.png",
    )


def _event_banner_url(server: str, data: dict[str, Any]) -> str:
    asset_bundle_name = _text(data.get("assetBundleName") or data.get("asset_bundle_name"), server)
    return f"{ASSET_BASE}/assets/{_normalize_server(server)}/event/{asset_bundle_name}/images_rip/banner.png"


def _event_logo_url(server: str, data: dict[str, Any]) -> str:
    asset_bundle_name = _text(data.get("assetBundleName") or data.get("asset_bundle_name"), server)
    return f"{ASSET_BASE}/assets/{_normalize_server(server)}/event/{asset_bundle_name}/images_rip/logo.png"


def _comic_image_url(server: str, data: dict[str, Any]) -> str:
    asset_bundle_name = _text(data.get("assetBundleName") or data.get("asset_bundle_name"), server)
    comic_type = "fourframe" if "fourframe" in asset_bundle_name else "singleframe"
    return (
        f"{ASSET_BASE}/assets/{_normalize_server(server)}/comic/comic_{comic_type}/"
        f"{asset_bundle_name}_rip/{asset_bundle_name}.png"
    )


def _song_audio_url(song_id: int, server: str) -> str:
    return f"{ASSET_BASE}/assets/{_normalize_server(server)}/sound/bgm{song_id:03d}_rip/bgm{song_id:03d}.mp3"


def _format_event_attributes(value: Any) -> str:
    if isinstance(value, list):
        parts = []
        for item in value:
            if not isinstance(item, dict):
                continue
            attr = _text(item.get("attribute"))
            percent = _format_percent(item.get("percent"))
            if attr != "未知" or percent != "未知":
                parts.append(f"{attr} {percent}")
        if parts:
            return " / ".join(parts)
    if isinstance(value, dict):
        attr = _text(value.get("attribute"))
        percent = _format_percent(value.get("percent"))
        if attr != "未知" or percent != "未知":
            return f"{attr} {percent}"
    return _text(value)


def _format_event_characters(value: Any, server: str) -> str:
    if isinstance(value, list):
        parts = []
        for item in value:
            if not isinstance(item, dict):
                continue
            character_id = item.get("characterId") or item.get("character_id") or item.get("id")
            character_name = _character_name_for_id(character_id, server)
            percent = _format_percent(item.get("percent"))
            if character_name != "未知" or percent != "未知":
                parts.append(f"{character_name} {percent}" if percent != "未知" else character_name)
        if parts:
            return " / ".join(parts)
    if isinstance(value, dict):
        character_id = value.get("characterId") or value.get("character_id") or value.get("id")
        character_name = _character_name_for_id(character_id, server)
        percent = _format_percent(value.get("percent"))
        if character_name != "未知" or percent != "未知":
            return f"{character_name} {percent}" if percent != "未知" else character_name
    return _text(value)


def _format_related_music(value: Any, server: str) -> str:
    if value in (None, "", [], {}):
        return "未知"

    items = value if isinstance(value, list) else [value]
    parts: list[str] = []

    for item in items:
        if isinstance(item, dict):
            music_id = _number(item.get("musicId") or item.get("music_id") or item.get("id"))
            title = _text(item.get("musicTitle") or item.get("title") or item.get("name"), server, default="")
            if title:
                parts.append(f"{music_id} {title}" if music_id != "未知" else title)
            elif music_id != "未知":
                parts.append(music_id)
        else:
            text = _text(item, server, default="")
            if text:
                parts.append(text)

    return " / ".join(parts[:6]) if parts else "未知"


def _format_character(character_id: int, server: str, data: dict[str, Any]) -> str:
    name = _text(data.get("characterName") or data.get("name"), server)
    band_name = _band_name_for_character_id(character_id, server)
    if band_name == "未知":
        band_name = _band_name_for_id(data.get("bandId") or data.get("band_id"), server)
    color_code = _text(data.get("colorCode") or data.get("color_code"), server)
    birthday = _character_birthday_display(data, server)
    voice_actor = _character_profile_field(data, server, "characterVoice")
    school = _character_profile_field(data, server, "school")
    height = _character_profile_field(data, server, "height", "heightCm", "height_cm")

    return "\n".join(
        [
            f"角色ID：{character_id}",
            f"名字：{name}",
            f"乐队：{band_name}",
            f"代表色：{color_code}",
            f"生日：{birthday}",
            f"声优：{voice_actor}",
            f"学校：{school}",
            f"身高：{height}",
        ]
    )


def _format_card(card_id: int, server: str, data: dict[str, Any]) -> str:
    title = _text(data.get("prefix") or data.get("cardName") or data.get("name"), server)
    character_id = _number(data.get("characterId") or data.get("character_id"), server)
    rarity = _number(data.get("rarity"), server)
    attribute = _text(data.get("attribute") or data.get("attr"), server)
    skill_id = _number(data.get("skillId") or data.get("skill_id"), server)
    band_name = _band_name_for_id(data.get("bandId") or data.get("band_id"), server)
    if band_name == "未知":
        band_name = _band_name_for_character_id(data.get("characterId") or data.get("character_id"), server)
    released_at = _format_server_mapping(data.get("releasedAt"), server)
    resource_set = _text(data.get("resourceSetName") or data.get("resource_set_name"), server)

    return "\n".join(
        [
            f"卡牌ID：{card_id}",
            f"名称：{title}",
            f"角色ID：{character_id}",
            f"稀有度：{rarity}",
            f"属性：{attribute}",
            f"技能ID：{skill_id}",
            f"乐队：{band_name}",
            f"公开时间：{released_at}",
            f"资源包：{resource_set}",
        ]
    )


def _format_event(event_id: int, server: str, data: dict[str, Any]) -> str:
    name = _text(data.get("eventName") or data.get("name"), server)
    event_type = _text(data.get("eventType") or data.get("type"), server)
    attributes = _format_event_attributes(data.get("attributes") or data.get("attribute"))
    start_at = _format_server_mapping(data.get("startAt"), server)
    end_at = _format_server_mapping(data.get("endAt"), server)
    rewards = data.get("pointRewards")
    ranking_rewards = data.get("rankingRewards")
    point_reward_count = len(rewards) if isinstance(rewards, list) else 0
    ranking_reward_count = len(ranking_rewards) if isinstance(ranking_rewards, list) else 0
    asset_bundle_name = _text(data.get("assetBundleName") or data.get("asset_bundle_name"), server)
    bonus = data.get("characters") or data.get("bonusCharacters") or data.get("bonusCharactersId") or data.get("bonusCharacterIds")

    return "\n".join(
        [
            f"活动ID：{event_id}",
            f"活动名：{name}",
            f"活动类型：{event_type}",
            f"属性：{attributes}",
            f"开始：{start_at}",
            f"结束：{end_at}",
            f"点数奖励条数：{point_reward_count}",
            f"排名奖励条数：{ranking_reward_count}",
            f"资源包：{asset_bundle_name}",
            f"加成角色：{_format_event_characters(bonus, server)}",
        ]
    )


def _format_event_thumbnail(server: str, event_id: int, data: dict[str, Any]) -> str:
    return _download_image(_event_banner_url(server, data), f"event_{event_id}_banner")


def _format_song(song_id: int, server: str, data: dict[str, Any]) -> str:
    title = _text(data.get("musicTitle") or data.get("title"), server)
    band_id = data.get("bandId") or data.get("band_id")
    band = _band_name_for_id(band_id, server)
    if band == "未知":
        band = _text(data.get("bandName") or data.get("band"), server)
    published_at = _format_server_mapping(data.get("publishedAt"), server)

    bpm_value = data.get("bpm")
    bpm = "未知"
    if isinstance(bpm_value, dict):
        bpm_candidates: list[str] = []
        picked = _pick_for_server(bpm_value, server, default=None)
        if isinstance(picked, dict):
            for key in ("bpm", "value", "speed"):
                if picked.get(key) not in (None, "", [], {}):
                    bpm_candidates.append(str(picked.get(key)))
                    break
        elif isinstance(picked, list):
            for item in picked:
                if isinstance(item, dict) and item.get("bpm") not in (None, "", [], {}):
                    bpm_candidates.append(str(item.get("bpm")))
                    break
        else:
            if picked not in (None, "", [], {}):
                bpm_candidates.append(str(picked))
        if not bpm_candidates:
            for value in bpm_value.values():
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and item.get("bpm") not in (None, "", [], {}):
                            bpm_candidates.append(str(item.get("bpm")))
                            break
                    if bpm_candidates:
                        break
        if bpm_candidates:
            bpm = bpm_candidates[0]
    elif bpm_value not in (None, "", [], {}):
        bpm = _text(bpm_value, server)

    length = _text(data.get("length"), server)
    composer = _text(data.get("composer"), server)
    lyricist = _text(data.get("lyricist"), server)
    arranger = _text(data.get("arranger"), server)

    notes = data.get("notes")
    note_stats: list[str] = []
    if isinstance(notes, dict):
        for diff in ("easy", "normal", "hard", "expert", "special"):
            if notes.get(diff) not in (None, "", [], {}):
                note_stats.append(f"{diff}={_number(notes.get(diff), server)}")
    elif isinstance(notes, list):
        note_stats.append(f"条目数={len(notes)}")
    note_stats_text = " / ".join(note_stats) if note_stats else "未知"

    return "\n".join(
        [
            f"歌曲ID：{song_id}",
            f"歌曲名：{title}",
            f"乐队：{band}",
            f"BPM：{bpm}",
            f"时长：{length}",
            f"作词：{lyricist}",
            f"作曲：{composer}",
            f"编曲：{arranger}",
            f"公开时间：{published_at}",
            f"数据统计：{note_stats_text}",
            f"音源：{_song_audio_url(song_id, server)}",
        ]
    )


def _format_comic(comic_id: int, server: str, data: dict[str, Any]) -> str:
    title = _text(data.get("title"), server)
    sub_title = _text(data.get("subTitle"), server)
    asset_bundle_name = _text(data.get("assetBundleName") or data.get("asset_bundle_name"), server)
    comic_type = "四格" if "fourframe" in asset_bundle_name else "单页"

    return "\n".join(
        [
            f"漫画ID：{comic_id}",
            f"标题：{title}",
            f"副标题：{sub_title}",
            f"类型：{comic_type}",
            f"资源包：{asset_bundle_name}",
        ]
    )


def _format_card_text_and_images(server: str, card_id: int, data: dict[str, Any]) -> tuple[str, list[str]]:
    text = _format_card(card_id, server, data)
    normal_url, trained_url = _card_image_urls(server, data)
    image_paths = []
    normal_path = _download_image(normal_url, f"card_{card_id}_normal")
    trained_path = _download_image(trained_url, f"card_{card_id}_trained")
    if normal_path:
        image_paths.append(normal_path)
    if trained_path:
        image_paths.append(trained_path)
    return text, image_paths


def _format_character_text_and_image(server: str, character_id: int, data: dict[str, Any]) -> tuple[str, str]:
    text = _format_character(character_id, server, data)
    icon_path = _download_image(_character_icon_url(character_id), f"character_{character_id}")
    return text, icon_path


def _format_event_text_and_image(server: str, event_id: int, data: dict[str, Any]) -> tuple[str, str]:
    text = _format_event(event_id, server, data)
    banner_path = _download_image(_event_banner_url(server, data), f"event_{event_id}_banner")
    return text, banner_path


def _format_song_text_and_image(server: str, song_id: int, data: dict[str, Any]) -> tuple[str, str]:
    text = _format_song(song_id, server, data)
    jacket_images = data.get("jacketImage") or data.get("jacketImages") or data.get("jacket_image") or data.get("jacket_images")
    cover_urls = _song_cover_candidates(server, song_id, jacket_images)
    cover_path = _download_first_working_image(cover_urls, f"song_{song_id}_cover")
    return text, cover_path


def _format_comic_text_and_image(server: str, comic_id: int, data: dict[str, Any]) -> tuple[str, str]:
    text = _format_comic(comic_id, server, data)
    image_path = _download_image(_comic_image_url(server, data), f"comic_{comic_id}")
    return text, image_path


@register("astrbot_plugin_bestdori_helper", "TTZW1001 and Codex", "Bestdori 查询助手", "3.2.0")
class BestdoriHelper(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.command_group("bd")
    def bd(self):
        pass

    @bd.command("help", alias={"帮助", "说明"})
    async def bd_help(self, event: AstrMessageEvent):
        yield event.plain_result(
            "Bestdori 查询助手|默认服务器：cn|指令：/bd 帮助；/bd 角色 [cn/jp] <ID>；/bd 卡牌 [cn/jp] <ID>；/bd 活动 [cn/jp] <ID>；/bd 歌曲 [cn/jp] <ID>；/bd 漫画 [cn/jp] <ID>|示例：/bd 卡牌 jp 947"
        )

    @bd.command("character", alias={"角色", "人物"})
    async def bd_character(self, event: AstrMessageEvent, first: str, second: Optional[int] = None):
        try:
            server, character_id = _resolve_server_and_id(first, second)
            data = await asyncio.to_thread(_get_character, character_id)
            text, icon_path = await asyncio.to_thread(_format_character_text_and_image, server, character_id, data)
        except Exception as exc:
            logger.exception("Bestdori character query failed")
            yield event.plain_result(f"查询失败：{exc}")
            return

        if icon_path:
            yield event.image_result(icon_path)
        yield event.plain_result(text)

    @bd.command("card", alias={"卡牌", "卡片"})
    async def bd_card(self, event: AstrMessageEvent, first: str, second: Optional[int] = None):
        try:
            server, card_id = _resolve_server_and_id(first, second)
            data = await asyncio.to_thread(_get_card, card_id)
            text, image_paths = await asyncio.to_thread(_format_card_text_and_images, server, card_id, data)
        except Exception as exc:
            logger.exception("Bestdori card query failed")
            yield event.plain_result(f"查询失败：{exc}")
            return

        for path in image_paths:
            yield event.image_result(path)
        yield event.plain_result(text)

    @bd.command("event", alias={"活动"})
    async def bd_event(self, event: AstrMessageEvent, first: str, second: Optional[int] = None):
        try:
            server, event_id = _resolve_server_and_id(first, second)
            data = await asyncio.to_thread(_get_event, event_id)
            text, banner_path = await asyncio.to_thread(_format_event_text_and_image, server, event_id, data)
        except Exception as exc:
            logger.exception("Bestdori event query failed")
            yield event.plain_result(f"查询失败：{exc}")
            return

        if banner_path:
            yield event.image_result(banner_path)
        yield event.plain_result(text)

    @bd.command("song", alias={"歌曲", "音源"})
    async def bd_song(self, event: AstrMessageEvent, first: str, second: Optional[int] = None):
        try:
            server, song_id = _resolve_server_and_id(first, second)
            data = await asyncio.to_thread(_get_song, song_id)
            text, cover_path = await asyncio.to_thread(_format_song_text_and_image, server, song_id, data)
        except Exception as exc:
            logger.exception("Bestdori song query failed")
            yield event.plain_result(f"查询失败：{exc}")
            return

        if cover_path:
            yield event.image_result(cover_path)
        yield event.plain_result(text)

    @bd.command("comic", alias={"漫画", "四格"})
    async def bd_comic(self, event: AstrMessageEvent, first: str, second: Optional[int] = None):
        try:
            server, comic_id = _resolve_server_and_id(first, second)
            data = await asyncio.to_thread(_get_comic, comic_id)
            text, thumb_path = await asyncio.to_thread(_format_comic_text_and_image, server, comic_id, data)
        except Exception as exc:
            logger.exception("Bestdori comic query failed")
            yield event.plain_result(f"查询失败：{exc}")
            return

        if thumb_path:
            yield event.image_result(thumb_path)
        yield event.plain_result(text)

    async def terminate(self):
        pass
