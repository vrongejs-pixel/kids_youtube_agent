
# -*- coding: utf-8 -*-
import datetime as dt
import html
import json
import math
import os
import re
import time

import requests

# ============================================================
# EXPOSED FINDER 1.0
# Поиск вирусных длинных видео об необычных и великих людях
# ============================================================

VERSION = "EXPOSED FINDER 1.0"

YT_API_KEY = os.environ.get("YT_API_KEY")
TG_TOKEN = os.environ.get("TG_TOKEN")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID")

BASE = "https://www.googleapis.com/youtube/v3"
SENT_FILE = "sent_videos.json"

# Основные ограничения
SEARCH_DAYS = 30
MAX_SUBS = 20000
PREFERRED_SUBS = 10000

# Shorts исключаем: оставляем видео длиннее 3 минут.
MIN_DURATION_SECONDS = 181

# Поисковая нагрузка
SEARCH_RESULTS_PER_QUERY = 50
MAX_SEARCH_CALLS = 8
MAX_CHANNELS_TO_ANALYZE = 150
HISTORY_PAGES = 3
HISTORY_TARGET = 10

# Сколько находок отправлять в Telegram
MAX_REPORT_RESULTS = 25

NOW = dt.datetime.now(dt.timezone.utc)
PUBLISHED_AFTER = (
    NOW - dt.timedelta(days=SEARCH_DAYS)
).isoformat(timespec="seconds").replace("+00:00", "Z")

SESSION = requests.Session()


# ============================================================
# ПОИСКОВЫЕ ЗАПРОСЫ
# Каждый день ищем по разным формулировкам.
# Политика поиска: необычные люди, гении, открытия, биографии.
# ============================================================

QUERIES = [
    "forgotten genius documentary",
    "unknown inventor true story",
    "forgotten scientist biography documentary",
    "extraordinary people who changed history",
    "genius ahead of his time documentary",
    "unknown people who changed the world",
    "unsung heroes historical documentary",
    "incredible true story of a historical person",
    "forgotten pioneers and inventors",
    "mysterious life of a famous person",
    "little known facts about historical figures",
    "the man who changed history documentary",
    "the woman who changed history documentary",
    "brilliant minds forgotten by history",
    "extraordinary human achievements documentary",
    "unknown genius true story",
    "the most unusual people in history",
    "forgotten historical figures documentary",
    "remarkable people with incredible stories",
    "scientists whose discoveries changed the world",
]


# ============================================================
# API
# ============================================================

class YouTubeAPIError(Exception):
    def __init__(self, message, reason=""):
        super().__init__(message)
        self.reason = reason


def api(endpoint, **params):
    if not YT_API_KEY:
        raise RuntimeError("Не задан YT_API_KEY")

    params["key"] = YT_API_KEY

    response = SESSION.get(
        f"{BASE}/{endpoint}",
        params=params,
        timeout=40
    )

    try:
        data = response.json()
    except Exception:
        raise RuntimeError(
            f"YouTube API вернул некорректный ответ: HTTP {response.status_code}"
        )

    if "error" in data:
        error = data["error"]
        errors = error.get("errors", [])
        reason = errors[0].get("reason", "") if errors else ""
        message = error.get("message", "Ошибка YouTube API")
        raise YouTubeAPIError(message, reason)

    return data


def chunks(items, size=50):
    for i in range(0, len(items), size):
        yield items[i:i + size]


# ============================================================
# ВРЕМЯ И ДЛИТЕЛЬНОСТЬ
# ============================================================

def parse_duration(value):
    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        value or ""
    )

    if not match:
        return 0

    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)

    return hours * 3600 + minutes * 60 + seconds


def format_duration(seconds):
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60

    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"

    return f"{minutes}:{secs:02d}"


def parse_date(value):
    try:
        return dt.datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except Exception:
        return NOW


def get_age_days(published_at):
    published = parse_date(published_at)
    return max((NOW - published).total_seconds() / 86400, 0.1)


def format_age(days):
    if days < 1:
        return f"{max(1, int(days * 24))} ч."
    if days < 2:
        return "1 день"
    return f"{int(days)} дн."


# ============================================================
# ИСТОРИЯ ОТПРАВЛЕННЫХ ВИДЕО
# ============================================================

def load_sent_videos():
    if not os.path.exists(SENT_FILE):
        return set()

    try:
        with open(SENT_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except Exception:
        return set()


def save_sent_videos(sent):
    try:
        # Не храним бесконечно старые ID
        values = list(sent)[-5000:]

        with open(SENT_FILE, "w", encoding="utf-8") as file:
            json.dump(values, file, ensure_ascii=False)
    except Exception as error:
        print(f"Ошибка сохранения истории: {error}")


# ============================================================
# ПОИСК ВИДЕО
# ============================================================

def get_daily_queries():
    # Меняем набор запросов каждый день.
    day_number = NOW.date().toordinal()
    start = (day_number * 3) % len(QUERIES)

    rotated = QUERIES[start:] + QUERIES[:start]
    return rotated[:MAX_SEARCH_CALLS]


def search_videos():
    found = {}
    search_calls = 0
    quota_stopped = False

    queries = get_daily_queries()

    for index, query in enumerate(queries):
        # Чередуем поиск самых просматриваемых и самых новых.
        order = "viewCount" if index % 2 == 0 else "date"

        try:
            data = api(
                "search",
                part="id",
                q=query,
                type="video",
                order=order,
                publishedAfter=PUBLISHED_AFTER,
                maxResults=SEARCH_RESULTS_PER_QUERY,
                relevanceLanguage="en",
                regionCode="US"
            )

            search_calls += 1

            for item in data.get("items", []):
                video_id = item.get("id", {}).get("videoId")

                if video_id:
                    found[video_id] = query

            print(
                f"Поиск {search_calls}/{MAX_SEARCH_CALLS}: "
                f"{query} | {order} | найдено ID: {len(found)}"
            )

        except YouTubeAPIError as error:
            print(f"Ошибка поиска '{query}': {error}")

            if error.reason in (
                "quotaExceeded",
                "dailyLimitExceeded"
            ):
                quota_stopped = True
                print("Лимит YouTube API исчерпан. Останавливаем поиск.")
                break

        except Exception as error:
            print(f"Ошибка поиска '{query}': {error}")

        time.sleep(0.15)

    print(f"Всего поисковых запросов: {search_calls}")
    print(f"Уникальных видео: {len(found)}")

    return found, quota_stopped


# ============================================================
# ПОЛУЧЕНИЕ ПОДРОБНОСТЕЙ О ВИДЕО
# ============================================================

def get_video_details(video_ids):
    results = []

    for part in chunks(list(video_ids), 50):
        data = api(
            "videos",
            part="snippet,statistics,contentDetails",
            id=",".join(part)
        )

        results.extend(data.get("items", []))

    return results


# ============================================================
# ИНФОРМАЦИЯ О КАНАЛАХ
# ============================================================

def get_channel_details(channel_ids):
    results = {}

    for part in chunks(list(channel_ids), 50):
        data = api(
            "channels",
            part="snippet,statistics,contentDetails",
            id=",".join(part)
        )

        for channel in data.get("items", []):
            stats = channel.get("statistics", {})
            snippet = channel.get("snippet", {})
            content = channel.get("contentDetails", {})

            # Если подписчики скрыты, мы не можем проверить лимит.
            if stats.get("hiddenSubscriberCount", False):
                continue

            if "subscriberCount" not in stats:
                continue

            subscribers = int(stats["subscriberCount"])

            if subscribers < 1 or subscribers > MAX_SUBS:
                continue

            uploads = content.get(
                "relatedPlaylists", {}
            ).get("uploads", "")

            results[channel["id"]] = {
                "title": snippet.get("title", "Unknown channel"),
                "subscribers": subscribers,
                "uploads": uploads
            }

    return results


# ============================================================
# ИСТОРИЯ КАНАЛА
# Получаем последние длинные видео канала.
# Текущие найденные кандидаты исключаем из базы сравнения.
# ============================================================

def get_channel_history(channel_id, uploads_playlist, exclude_ids):
    if not uploads_playlist:
        return []

    history = []
    page_token = None

    for page_number in range(HISTORY_PAGES):
        params = {
            "part": "contentDetails",
            "playlistId": uploads_playlist,
            "maxResults": 50
        }

        if page_token:
            params["pageToken"] = page_token

        data = api("playlistItems", **params)

        ids = [
            item.get("contentDetails", {}).get("videoId")
            for item in data.get("items", [])
        ]

        ids = [video_id for video_id in ids if video_id]

        if ids:
            details = get_video_details(ids)

            for item in details:
                video_id = item["id"]

                if video_id in exclude_ids:
                    continue

                content = item.get("contentDetails", {})
                stats = item.get("statistics", {})

                duration = parse_duration(
                    content.get("duration", "PT0S")
                )

                if duration <= MIN_DURATION_SECONDS:
                    continue

                views = int(stats.get("viewCount", 0))

                history.append({
                    "id": video_id,
                    "views": views
                })

        if len(history) >= HISTORY_TARGET:
            break

        page_token = data.get("nextPageToken")

        if not page_token:
            break

    # Самые новые подходящие длинные видео первыми.
    return history[:HISTORY_TARGET]


# ============================================================
# МЕДИАНА И ОЦЕНКА АНОМАЛИИ
# ============================================================

def calculate_median(values):
    if not values:
        return 0

    values = sorted(values)
    count = len(values)
    middle = count // 2

    if count % 2:
        return values[middle]

    return (values[middle - 1] + values[middle]) / 2


def analyze_candidate(video, channel, history):
    stats = video.get("statistics", {})
    snippet = video.get("snippet", {})
    content = video.get("contentDetails", {})

    video_id = video["id"]
    views = int(stats.get("viewCount", 0))
    subscribers = channel["subscribers"]

    published_at = snippet.get("publishedAt", "")
    age_days = get_age_days(published_at)

    duration = parse_duration(
        content.get("duration", "PT0S")
    )

    views_per_day = int(views / max(age_days, 1))

    views_per_sub = round(
        views / max(subscribers, 1), 1
    )

    history_views = [item["views"] for item in history]
    median_views = calculate_median(history_views)

    if len(history_views) >= 3 and median_views > 0:
        outlier = round(views / median_views, 1)
    else:
        outlier = None

    # Приоритет каналу до 10 000 подписчиков.
    preferred = subscribers <= PREFERRED_SUBS

    # Классификация. Это метки, а не жёсткие фильтры.
    if outlier is not None and outlier >= 10:
        tier = "GOLD"
        tier_name = "ЗОЛОТАЯ НАХОДКА"
        tier_order = 1

    elif outlier is not None and outlier >= 5:
        tier = "STRONG"
        tier_name = "СИЛЬНАЯ АНОМАЛИЯ"
        tier_order = 2

    elif outlier is not None and outlier >= 3:
        tier = "INTERESTING"
        tier_name = "ИНТЕРЕСНАЯ АНОМАЛИЯ"
        tier_order = 3

    elif views_per_sub >= 10 and views >= 5000:
        tier = "BREAKOUT"
        tier_name = "ХИТ МАЛЕНЬКОГО КАНАЛА"
        tier_order = 4

    elif views >= 50000:
        tier = "STABLE"
        tier_name = "СТАБИЛЬНЫЙ ХИТ"
        tier_order = 5

    else:
        tier = "CANDIDATE"
        tier_name = "КАНДИДАТ"
        tier_order = 6

    return {
        "video_id": video_id,
        "title": snippet.get("title", "Без названия"),
        "channel": channel["title"],
        "subscribers": subscribers,
        "views": views,
        "views_per_sub": views_per_sub,
        "views_per_day": views_per_day,
        "age_days": age_days,
        "age_text": format_age(age_days),
        "published": published_at[:10],
        "duration": format_duration(duration),
        "median": int(median_views),
        "history_count": len(history_views),
        "outlier": outlier,
        "tier": tier,
        "tier_name": tier_name,
        "tier_order": tier_order,
        "preferred": preferred,
        "url": f"https://www.youtube.com/watch?v={video_id}"
    }


# ============================================================
# ПОДГОТОВКА TELEGRAM
# ============================================================

def send_telegram_message(message):
    if not TG_TOKEN or not TG_CHAT_ID:
        print("Не заданы TG_TOKEN или TG_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"

    response = SESSION.post(
        url,
        data={
            "chat_id": TG_CHAT_ID,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        },
        timeout=40
    )

    try:
        data = response.json()
    except Exception:
        print("Telegram вернул некорректный ответ.")
        return False

    if not data.get("ok"):
        print(f"Ошибка Telegram: {data}")
        return False

    return True


def send_report(results):
    if not results:
        return send_telegram_message(
            "🔎 <b>EXPOSED FINDER</b>\n\n"
            "Сегодня новых подходящих видео не найдено.\n"
            "Поиск выполнен. Следующий запуск проверит новые публикации."
        )

    lines = [
        "🎯 <b>EXPOSED FINDER 1.0</b>",
        "Поиск необычных людей и великих историй",
        f"Дата отчёта: {NOW.strftime('%d.%m.%Y')}",
        f"Найдено новых видео: {len(results)}",
        ""
    ]

    for index, item in enumerate(results, 1):
        title = html.escape(item["title"])
        channel = html.escape(item["channel"])

        outlier_text = (
            f"x{item['outlier']}"
            if item["outlier"] is not None
            else "недостаточно истории"
        )

        preferred_text = (
            "⭐ Приоритетный канал"
            if item["preferred"]
            else ""
        )

        lines.extend([
            f"<b>{index}. {html.escape(item['tier_name'])}</b>",
            f"<b>{title}</b>",
            f"Канал: {channel}",
            f"Подписчики: {item['subscribers']:,}",
            f"Просмотры: <b>{item['views']:,}</b>",
            f"Медиана канала: {item['median']:,}",
            f"Аномальность: <b>{outlier_text}</b>",
            f"Просмотров / подписчик: {item['views_per_sub']}x",
            f"Среднее в день: {item['views_per_day']:,}",
            f"Возраст: {item['age_text']} | Длительность: {item['duration']}",
            f"История: {item['history_count']} длинных видео",
            preferred_text,
            f'<a href="{item["url"]}">СМОТРЕТЬ ВИДЕО</a>',
            ""
        ])

    # Telegram ограничивает длину одного сообщения.
    # Разбиваем отчёт на части, если он слишком длинный.
    blocks = []
    current = "🎯 <b>EXPOSED FINDER 1.0</b>\n\n"

    for line in lines[4:]:
        addition = line + "\n"

        if len(current) + len(addition) > 3800:
            blocks.append(current)
            current = ""

        current += addition

    if current.strip():
        blocks.append(current)

    for block in blocks:
        if not send_telegram_message(block):
            return False
        time.sleep(0.3)

    return True


# ============================================================
# ГЛАВНЫЙ ПРОЦЕСС
# ============================================================

def main():
    print("=" * 55)
    print(VERSION)
    print("Поиск необычных людей и вирусных историй")
    print(f"Период: последние {SEARCH_DAYS} дней")
    print(f"Максимум подписчиков: {MAX_SUBS}")
    print("=" * 55)

    sent = load_sent_videos()

    # 1. Поиск видео
    found, quota_stopped = search_videos()

    if not found:
        send_report([])
        return

    # 2. Получаем подробности видео
    video_details = get_video_details(found.keys())

    candidates = []

    for video in video_details:
        video_id = video["id"]

        if video_id in sent:
            continue

        snippet = video.get("snippet", {})
        content = video.get("contentDetails", {})
        stats = video.get("statistics", {})

        published = parse_date(
            snippet.get("publishedAt", "")
        )

        age_days = (NOW - published).total_seconds() / 86400

        if age_days < 0 or age_days > SEARCH_DAYS:
            continue

        duration = parse_duration(
            content.get("duration", "PT0S")
        )

        if duration <= MIN_DURATION_SECONDS:
            continue

        views = int(stats.get("viewCount", 0))

        candidates.append({
            "video": video,
            "views": views,
            "query": found.get(video_id, "")
        })

    if not candidates:
        send_report([])
        return

    # 3. Получаем данные каналов
    channel_ids = {
        item["video"]["snippet"]["channelId"]
        for item in candidates
    }

    channels = get_channel_details(channel_ids)

    eligible = []

    for item in candidates:
        channel_id = item["video"]["snippet"]["channelId"]

        if channel_id not in channels:
            continue

        eligible.append(item)

    # Сначала анализируем каналы с лучшими предварительными сигналами.
    eligible.sort(
        key=lambda x: (
            x["views"] / max(
                channels[x["video"]["snippet"]["channelId"]]["subscribers"],
                1
            ),
            x["views"]
        ),
        reverse=True
    )

    # 4. Собираем кандидатов по каналам
    channel_candidates = {}

    for item in eligible:
        channel_id = item["video"]["snippet"]["channelId"]
        channel_candidates.setdefault(channel_id, []).append(item)

    # Ограничиваем число каналов для контроля API-нагрузки.
    selected_channel_ids = list(channel_candidates.keys())[
        :MAX_CHANNELS_TO_ANALYZE
    ]

    all_candidate_ids = {
        item["video"]["id"] for item in eligible
    }

    results = []

    # 5. Анализируем историю каждого канала
    for number, channel_id in enumerate(selected_channel_ids, 1):
        channel = channels[channel_id]

        print(
            f"Анализ канала {number}/{len(selected_channel_ids)}: "
            f"{channel['title']}"
        )

        try:
            history = get_channel_history(
                channel_id,
                channel["uploads"],
                all_candidate_ids
            )

            for candidate in channel_candidates[channel_id]:
                analysis = analyze_candidate(
                    candidate["video"],
                    channel,
                    history
                )

                analysis["query"] = candidate["query"]
                results.append(analysis)

        except YouTubeAPIError as error:
            print(f"Ошибка истории канала: {error}")

            if error.reason in (
                "quotaExceeded",
                "dailyLimitExceeded"
            ):
                print("Квота закончилась во время анализа каналов.")
                break

        except Exception as error:
            print(f"Ошибка анализа канала: {error}")

    # 6. Сортировка
    results.sort(
        key=lambda x: (
            x["tier_order"],
            x["preferred"],
            x["outlier"] if x["outlier"] is not None else 0,
            x["views_per_sub"],
            x["views_per_day"],
            x["views"]
        ),
        reverse=False
    )

    # При одинаковом уровне выше должны быть приоритетные каналы
    results.sort(
        key=lambda x: (
            x["tier_order"],
            not x["preferred"],
            -(x["outlier"] or 0),
            -x["views_per_sub"],
            -x["views_per_day"],
            -x["views"]
        )
    )

    report_results = results[:MAX_REPORT_RESULTS]

    print(f"Подходящих кандидатов: {len(results)}")
    print(f"В отчёт попадёт: {len(report_results)}")

    # 7. Отправляем Telegram
    success = send_report(report_results)

    if success:
        for item in report_results:
            sent.add(item["video_id"])

        save_sent_videos(sent)
        print("Отчёт успешно отправлен в Telegram.")
    else:
        print("Отчёт не отправлен. История не обновлена.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"КРИТИЧЕСКАЯ ОШИБКА: {error}")
        raise

def api(endpoint, **params):
    params["key"] = YT_API_KEY
    r = requests.get(f"{BASE}/{endpoint}", params=params, timeout=30)
    data = r.json()
    if "error" in data:
        raise RuntimeError(data["error"].get("message", "Ошибка API"))
    return data


def chunks(items, size=50):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def parse_duration(duration_str):
    """Переводит формат времени YouTube (например, PT4M13S) в секунды."""
    match_h = re.search(r'(\d+)H', duration_str)
    match_m = re.search(r'(\d+)M', duration_str)
    match_s = re.search(r'(\d+)S', duration_str)
    
    h = int(match_h.group(1)) if match_h else 0
    m = int(match_m.group(1)) if match_m else 0
    s = int(match_s.group(1)) if match_s else 0
    
    return h * 3600 + m * 60 + s


def load_sent_videos():
    if os.path.exists(SENT_FILE):
        try:
            with open(SENT_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_sent_videos(sent_set):
    try:
        with open(SENT_FILE, "w", encoding="utf-8") as f:
            json.dump(list(sent_set), f, ensure_ascii=False)
    except Exception as e:
        print(f"Ошибка сохранения истории отправки: {e}")


def get_channel_median_views(channel_id):
    """Считает медиану просмотров других видео канала для Outlier Score."""
    try:
        ch_res = api("channels", part="contentDetails", id=channel_id)
        items = ch_res.get("items", [])
        if not items:
            return 0, 0
        
        uploads_playlist_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_res = api("playlistItems", part="contentDetails", maxResults=50, playlistId=uploads_playlist_id)
        video_ids = [item["contentDetails"]["videoId"] for item in pl_res.get("items", [])]
        
        if not video_ids:
            return 0, 0
            
        views_list = []
        for part in chunks(video_ids, 50):
            vid_res = api("videos", part="statistics", id=",".join(part))
            for v_item in vid_res.get("items", []):
                v_count = int(v_item.get("statistics", {}).get("viewCount", 0))
                views_list.append(v_count)
                
        if not views_list:
            return 0, 0
            
        s_views = pd.Series(views_list)
        return float(s_views.median()), len(views_list)
    except Exception:
        return 0, 0


def send_telegram_message(msg):
    if not TG_TOKEN or not TG_CHAT_ID:
        print("Telegram токен или Chat ID не заданы.")
        return
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    payload = {
        'chat_id': TG_CHAT_ID,
        'text': msg,
        'parse_mode': 'Markdown',
        'disable_web_page_preview': True
    }
    requests.post(url, data=payload, timeout=30)


def main():
    sent_videos = load_sent_videos()
    since = "2026-08-01T00:00:00Z"
    results = []
    processed_channels_cache = {}

    for niche in NICHES:
        try:
            found = api("search", part="id", q=niche, type="video", order="relevance",
                        publishedAfter=since, maxResults=30, relevanceLanguage="en")
            ids = [i["id"]["videoId"] for i in found.get("items", []) if "videoId" in i.get("id", {})]
            if not ids:
                continue

            for part in chunks(ids, 50):
                res = api("videos", part="statistics,snippet,contentDetails", id=",".join(part))
                
                channel_ids = list(set(it["snippet"]["channelId"] for it in res.get("items", [])))
                channels_info = {}
                
                if channel_ids:
                    for ch_part in chunks(channel_ids, 50):
                        ch_res = api("channels", part="statistics,snippet", id=",".join(ch_part))
                        for ch in ch_res.get("items", []):
                            ch_stat = ch.get("statistics", {})
                            ch_snip = ch.get("snippet", {})
                            channels_info[ch["id"]] = {
                                "title": ch_snip.get("title", ""),
                                "subscribers": int(ch_stat.get("subscriberCount", 0))
                            }

                for it in res.get("items", []):
                    vid_id = it['id']
                    if vid_id in sent_videos:
                        continue

                    st = it.get("statistics", {})
                    sn = it["snippet"]
                    cd = it.get("contentDetails", {})
                    
                    # Фильтр от коротких роликов (Shorts) < 60 сек
                    duration_sec = parse_duration(cd.get("duration", "PT0S"))
                    if duration_sec < 60:
                        continue

                    views = int(st.get("viewCount", 0))
                    ch_id = sn["channelId"]
                    
                    if ch_id not in channels_info:
                        continue
                        
                    ch_data = channels_info[ch_id]
                    subs = ch_data["subscribers"]

                    # Условие: канал до 5000 подписчиков, просмотров от 10к
                    if subs < MAX_SUBS and views >= MIN_VIEWS:
                        
                        if ch_id not in processed_channels_cache:
                            median_views, total_vids = get_channel_median_views(ch_id)
                            processed_channels_cache[ch_id] = (median_views, total_vids)
                        else:
                            median_views, total_vids = processed_channels_cache[ch_id]

                        effective_median = median_views if median_views > 0 else max(subs, 100)
                        outlier_score = round(views / effective_median, 1)

                        if outlier_score >= MIN_OUTLIER_SCORE:
                            published_at_utc = sn.get("publishedAt", "")
                            days_active = 1
                            if published_at_utc:
                                dt_utc = dt.datetime.fromisoformat(published_at_utc.replace('Z', '+00:00'))
                                days_active = max((NOW - dt_utc).days, 1)

                            views_per_day = int(views / days_active)

                            hypothesis = (
                                f"Ролик набрал в {outlier_score} раз больше просмотров, чем медиана канала ({int(median_views)} из {total_vids} роликов). "
                                f"Скорость: {views_per_day} просмотров в день при базе в {subs} подписчиков."
                            )

                            results.append({
                                "video_id": vid_id,
                                "Ниша": niche,
                                "Канал": ch_data["title"],
                                "Подписчики": subs,
                                "Просмотры": views,
                                "Медиана": int(median_views),
                                "OutlierScore": outlier_score,
                                "ПросмотровВДень": views_per_day,
                                "Гипотеза": hypothesis,
                                "Ссылка": f"https://youtube.com/watch?v={vid_id}"
                            })
        except Exception as e:
            print(f"Ошибка при обработке ниши '{niche}': {e}")

    if results:
        df = pd.DataFrame(results)
        df = df.drop_duplicates(subset=['Ссылка']).sort_values(by='OutlierScore', ascending=False)
        
        msg = "🎯 *РЕЙТИНГ АНОМАЛЬНЫХ ДЕТСКИХ ВИДЕО (Outlier Analysis):*\n\n"
        for _, row in df.head(10).iterrows():
            msg += f"• *{row['Канал']}* (Subs: {row['Подписчики']})\n"
            msg += f"  🔎 Запрос: {row['Ниша']}\n"
            msg += f"  🔥 Просмотры: *{row['Просмотры']}* (Медиана канала: {row['Медиана']})\n"
            msg += f"  🚀 **Outlier Score: x{row['OutlierScore']}** | ⚡ {row['ПросмотровВДень']} пр./день\n"
            msg += f"  💡 *Причина успеха:* {row['Гипотеза']}\n"
            msg += f"  🎬 [Смотреть ролик]({row['Ссылка']})\n\n"
            
            sent_videos.add(row['video_id'])
            
        send_telegram_message(msg)
        save_sent_videos(sent_videos)
        print("Отчет успешно отправлен в Telegram!")
    else:
        print("Подходящих аномалий по заданным критериям не найдено.")


if __name__ == "__main__":
    main()
