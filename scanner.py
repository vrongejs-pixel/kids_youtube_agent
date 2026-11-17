

# -*- coding: utf-8 -*-
import datetime as dt
import html
import json
import os
import re
import time
import requests

# ============================================================
# BRAIN CHALLENGE FINDER 2.0
# Viral outlier scanner: family-friendly Brain Challenge topics
# ============================================================

VERSION = "BRAIN CHALLENGE FINDER 2.0"

YT_API_KEY = os.environ.get("YT_API_KEY")
TG_TOKEN = os.environ.get("TG_TOKEN")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID")

BASE = "https://www.googleapis.com/youtube/v3"
SENT_FILE = "brain_challenge_sent_videos.json"

# SEARCH SETTINGS
SEARCH_DAYS = 60
MIN_DURATION_SECONDS = 240
MAX_DURATION_SECONDS = 900

MIN_SUBS = 1
MAX_SUBS = 30000
PREFERRED_SUBS = 10000

SEARCH_RESULTS_PER_QUERY = 50
MAX_SEARCH_CALLS = 10

# CHANNEL ANALYSIS
MAX_CHANNELS_TO_ANALYZE = 50
HISTORY_PAGES = 2
HISTORY_TARGET = 10

# REPORT
MAX_REPORT_RESULTS = 20
MIN_VIEWS_FOR_OUTLIER = 3000
TELEGRAM_LIMIT = 3800

NOW = dt.datetime.now(dt.timezone.utc)
PUBLISHED_AFTER = (
    NOW - dt.timedelta(days=SEARCH_DAYS)
).isoformat(timespec="seconds").replace("+00:00", "Z")

SESSION = requests.Session()

# ============================================================
# SEARCH TOPICS
# Широкая аудитория: дети, подростки и взрослые
# ============================================================

QUERIES = [
    "spot the difference puzzle challenge",
    "find 5 differences picture puzzle",
    "spot the difference quiz multiple levels",
    "find the odd one out challenge",
    "odd one out picture quiz",
    "which picture is different brain test",
    "find the hidden object puzzle",
    "hidden objects brain challenge",
    "find hidden animals picture quiz",
    "guess the picture quiz challenge",
    "guess the emoji quiz",
    "emoji quiz guess the word",
    "guess the movie by emojis quiz",
    "visual brain test challenge",
    "visual IQ test puzzle",
    "optical illusion quiz challenge",
    "what do you see optical illusion",
    "impossible optical illusion test",
    "memory challenge picture quiz",
    "test your memory brain challenge",
    "picture memory test quiz",
    "logic puzzle challenge",
    "fun logic riddles quiz",
    "brain teaser challenge",
    "visual riddles quiz",
    "matchstick puzzle challenge",
    "math puzzle quiz challenge",
    "guess the shadow picture quiz",
    "guess the animal quiz",
    "guess the logo quiz challenge",
    "guess the sound quiz",
    "what comes next pattern puzzle",
    "complete the picture puzzle",
    "which one does not belong quiz",
    "find the mistake picture puzzle",
    "can you solve these visual puzzles",
    "family brain games challenge",
    "general knowledge picture quiz",
    "true or false quiz challenge",
    "who is different picture puzzle",
]


class YouTubeAPIError(Exception):
    def __init__(self, message, reason=""):
        super().__init__(message)
        self.reason = reason


# ============================================================
# YOUTUBE API
# ============================================================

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
            f"YouTube API: некорректный ответ HTTP {response.status_code}"
        )

    if "error" in data:
        error = data["error"]
        errors = error.get("errors", [])
        reason = errors[0].get("reason", "") if errors else ""
        message = error.get("message", "Ошибка YouTube API")
        raise YouTubeAPIError(message, reason)

    if response.status_code >= 400:
        raise RuntimeError(
            f"YouTube API HTTP {response.status_code}"
        )

    return data


def chunks(items, size=50):
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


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
    minutes = seconds // 60
    secs = seconds % 60
    return f"{minutes}:{secs:02d}"


def parse_date(value):
    try:
        return dt.datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except Exception:
        return NOW


def get_age_days(value):
    published = parse_date(value)
    return max(
        (NOW - published).total_seconds() / 86400,
        0.1
    )


def format_age(days):
    if days < 1:
        return f"{max(1, int(days * 24))} ч."
    if days < 2:
        return "1 день"
    return f"{int(days)} дн."


# ============================================================
# SENT VIDEO DATABASE
# ============================================================

def load_sent_videos():
    if not os.path.exists(SENT_FILE):
        return set()

    try:
        with open(SENT_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except Exception as error:
        print("Не удалось прочитать историю:", error)
        return set()


def save_sent_videos(sent):
    try:
        values = list(sent)[-5000:]

        with open(SENT_FILE, "w", encoding="utf-8") as file:
            json.dump(values, file, ensure_ascii=False)

        print("История отправленных видео сохранена.")

    except Exception as error:
        print("Ошибка сохранения истории:", error)


# ============================================================
# DAILY QUERY ROTATION
# ============================================================

def get_daily_queries():
    day_number = NOW.date().toordinal()

    start = (day_number * MAX_SEARCH_CALLS) % len(QUERIES)

    rotated = QUERIES[start:] + QUERIES[:start]

    return rotated[:MAX_SEARCH_CALLS]


# ============================================================
# VIDEO SEARCH
# ============================================================

def search_videos():
    found = {}
    successful_calls = 0
    failed_calls = 0
    quota_stopped = False

    queries = get_daily_queries()

    print("\nSEARCH QUERIES:")
    for query in queries:
        print(" -", query)

    for index, query in enumerate(queries):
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
                videoDuration="medium",
                relevanceLanguage="en"
            )

            successful_calls += 1

            for item in data.get("items", []):
                video_id = item.get("id", {}).get("videoId")

                if video_id:
                    found.setdefault(video_id, set()).add(query)

            print(
                f"Поиск {successful_calls}/{MAX_SEARCH_CALLS}: "
                f"{query} | {order} | ID: {len(found)}"
            )

        except YouTubeAPIError as error:
            failed_calls += 1

            print(
                f"Ошибка поиска '{query}': "
                f"{error} | reason={error.reason}"
            )

            if error.reason in (
                "quotaExceeded",
                "dailyLimitExceeded"
            ):
                quota_stopped = True
                print("КВОТА YOUTUBE API ИСЧЕРПАНА.")
                break

        except Exception as error:
            failed_calls += 1
            print(f"Ошибка поиска '{query}': {error}")

        time.sleep(0.2)

    print("\nSEARCH SUMMARY")
    print("Успешных запросов:", successful_calls)
    print("Ошибок:", failed_calls)
    print("Уникальных видео:", len(found))

    return found, quota_stopped, successful_calls, failed_calls


# ============================================================
# VIDEO DETAILS
# ============================================================

def get_video_details(video_ids):
    results = []

    for part in chunks(video_ids, 50):
        data = api(
            "videos",
            part="snippet,statistics,contentDetails",
            id=",".join(part)
        )

        results.extend(data.get("items", []))

    return results


# ============================================================
# CHANNEL DETAILS
# ============================================================

def get_channel_details(channel_ids):
    results = {}

    for part in chunks(channel_ids, 50):
        data = api(
            "channels",
            part="snippet,statistics,contentDetails",
            id=",".join(part)
        )

        for channel in data.get("items", []):
            stats = channel.get("statistics", {})
            snippet = channel.get("snippet", {})
            content = channel.get("contentDetails", {})

            if stats.get("hiddenSubscriberCount", False):
                continue

            if "subscriberCount" not in stats:
                continue

            subscribers = int(stats["subscriberCount"])

            if subscribers < MIN_SUBS or subscribers > MAX_SUBS:
                continue

            uploads = (
                content.get("relatedPlaylists", {})
                .get("uploads", "")
            )

            results[channel["id"]] = {
                "title": snippet.get("title", "Unknown"),
                "subscribers": subscribers,
                "uploads": uploads
            }

    return results


# ============================================================
# CHANNEL VIDEO HISTORY
# ============================================================

def get_channel_history(
    channel_id,
    uploads_playlist,
    exclude_ids
):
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

        ids = [
            video_id for video_id in ids
            if video_id and video_id not in exclude_ids
        ]

        if ids:
            details = get_video_details(ids)

            for item in details:
                video_id = item["id"]

                content = item.get("contentDetails", {})
                stats = item.get("statistics", {})

                duration = parse_duration(
                    content.get("duration", "PT0S")
                )

                if not (
                    MIN_DURATION_SECONDS
                    <= duration
                    <= MAX_DURATION_SECONDS
                ):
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

    return history[:HISTORY_TARGET]


# ============================================================
# MEDIAN AND OUTLIER ANALYSIS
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

    views_per_day = round(views / max(age_days, 1), 1)
    views_per_sub = round(views / max(subscribers, 1), 1)

    history_views = [item["views"] for item in history]
    median_views = calculate_median(history_views)

    history_count = len(history)

    if history_count >= 3 and median_views > 0:
        outlier = round(views / median_views, 1)
    else:
        outlier = None

    preferred = subscribers <= PREFERRED_SUBS

    # A video needs a meaningful absolute audience too.
    if views < MIN_VIEWS_FOR_OUTLIER:
        tier = "REJECT"
        tier_name = "МАЛО ПРОСМОТРОВ"
        tier_order = 99

    elif outlier is not None and outlier >= 10:
        tier = "GOLD"
        tier_name = "ЗОЛОТАЯ АНОМАЛИЯ"
        tier_order = 1

    elif outlier is not None and outlier >= 5:
        tier = "STRONG"
        tier_name = "СИЛЬНАЯ АНОМАЛИЯ"
        tier_order = 2

    elif outlier is not None and outlier >= 3:
        tier = "INTERESTING"
        tier_name = "ИНТЕРЕСНАЯ АНОМАЛИЯ"
        tier_order = 3

    elif (
        history_count < 3
        and views >= 10000
        and views_per_sub >= 8
    ):
        tier = "BREAKOUT"
        tier_name = "ПРОРЫВ МАЛЕНЬКОГО КАНАЛА"
        tier_order = 4

    elif (
        outlier is None
        and views >= 20000
        and views_per_sub >= 10
    ):
        tier = "BREAKOUT"
        tier_name = "ПРОРЫВ МАЛЕНЬКОГО КАНАЛА"
        tier_order = 4

    else:
        tier = "REJECT"
        tier_name = "НЕТ СИЛЬНОЙ АНОМАЛИИ"
        tier_order = 99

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
        "history_count": history_count,
        "outlier": outlier,
        "tier": tier,
        "tier_name": tier_name,
        "tier_order": tier_order,
        "preferred": preferred,
        "url": f"https://www.youtube.com/watch?v={video_id}"
    }


# ============================================================
# TELEGRAM
# ============================================================

def send_telegram_message(message):
    if not TG_TOKEN or not TG_CHAT_ID:
        print("Не заданы TG_TOKEN или TG_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"

    try:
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

        data = response.json()

        if not data.get("ok"):
            print("Ошибка Telegram:", data)
            return False

        return True

    except Exception as error:
        print("Ошибка отправки Telegram:", error)
        return False


def send_report(results, diagnostics):
    if not results:
        message = (
            "🔎 <b>BRAIN CHALLENGE FINDER 2.0</b>\n\n"
            "Подходящих аномальных видео сегодня не найдено.\n\n"
            f"Успешных поисковых запросов: "
            f"{diagnostics['successful_calls']}\n"
            f"Ошибок поиска: {diagnostics['failed_calls']}\n"
            f"Найдено ID видео: {diagnostics['found_count']}\n"
            f"Подходящих кандидатов: {diagnostics['candidate_count']}\n\n"
            "Это не обязательно означает отсутствие вирусных видео: "
            "поиск охватывает только сегодняшнюю подборку запросов."
        )

        return send_telegram_message(message)

    header = (
        "🎯 <b>BRAIN CHALLENGE FINDER 2.0</b>\n"
        "Маленькие каналы и аномально успешные видео\n"
        f"Дата: {NOW.strftime('%d.%m.%Y')}\n"
        f"Найдено кандидатов: {len(results)}\n\n"
    )

    blocks = []
    current = header

    for index, item in enumerate(results, 1):
        title = html.escape(item["title"])
        channel = html.escape(item["channel"])

        if item["outlier"] is None:
            outlier_text = "недостаточно истории"
        else:
            outlier_text = f"x{item['outlier']}"

        priority = (
            "⭐ Приоритетный канал\n"
            if item["preferred"]
            else ""
        )

        block = (
            f"<b>{index}. {item['tier_name']}</b>\n"
            f"<b>{title}</b>\n"
            f"Канал: {channel}\n"
            f"Подписчики: {item['subscribers']:,}\n"
            f"Просмотры: <b>{item['views']:,}</b>\n"
            f"Медиана канала: {item['median']:,}\n"
            f"Аномальность: <b>{outlier_text}</b>\n"
            f"Просмотры / подписчик: {item['views_per_sub']}x\n"
            f"Просмотров в день: {item['views_per_day']:,.0f}\n"
            f"Возраст: {item['age_text']}\n"
            f"Длительность: {item['duration']}\n"
            f"История: {item['history_count']} видео\n"
            f"{priority}"
            f'<a href="{item["url"]}">ОТКРЫТЬ ВИДЕО</a>\n'
            "------------------------\n"
        )

        if len(current) + len(block) > TELEGRAM_LIMIT:
            blocks.append(current)
            current = ""

        current += block

    if current:
        blocks.append(current)

    for block in blocks:
        if not send_telegram_message(block):
            return False

        time.sleep(0.4)

    return True


# ============================================================
# MAIN
# ============================================================

def main():
    print("=" * 60)
    print(VERSION)
    print("Brain Challenge viral outlier search")
    print(f"Период поиска: {SEARCH_DAYS} дней")
    print("Длительность: 4–15 минут")
    print(f"Подписчики: {MIN_SUBS}–{MAX_SUBS}")
    print(f"Поисковых запросов за запуск: {MAX_SEARCH_CALLS}")
    print("=" * 60)

    if not YT_API_KEY:
        raise RuntimeError("Не задан YT_API_KEY")

    sent = load_sent_videos()

    found, quota_stopped, successful_calls, failed_calls = (
        search_videos()
    )

    diagnostics = {
        "successful_calls": successful_calls,
        "failed_calls": failed_calls,
        "found_count": len(found),
        "candidate_count": 0
    }

    if not found:
        if quota_stopped:
            send_telegram_message(
                "⚠️ <b>BRAIN CHALLENGE FINDER 2.0</b>\n\n"
                "Поиск остановлен: исчерпана квота YouTube API.\n"
                "Это не означает, что подходящих видео нет."
            )
        else:
            send_report([], diagnostics)

        if successful_calls == 0:
            raise RuntimeError(
                "Ни один поисковый запрос не завершился успешно."
            )

        return

    print("\nПолучаем подробности найденных видео...")
    video_details = get_video_details(found.keys())

    candidates = []

    for video in video_details:
        video_id = video["id"]

        if video_id in sent:
            continue

        snippet = video.get("snippet", {})
        content = video.get("contentDetails", {})

        published = parse_date(
            snippet.get("publishedAt", "")
        )

        age_days = (
            NOW - published
        ).total_seconds() / 86400

        if age_days < 0 or age_days > SEARCH_DAYS:
            continue

        duration = parse_duration(
            content.get("duration", "PT0S")
        )

        if not (
            MIN_DURATION_SECONDS
            <= duration
            <= MAX_DURATION_SECONDS
        ):
            continue

        candidates.append(video)

    diagnostics["candidate_count"] = len(candidates)

    print("Видео после фильтрации:", len(candidates))

    if not candidates:
        send_report([], diagnostics)
        return

    channel_ids = {
        video["snippet"]["channelId"]
        for video in candidates
    }

    channels = get_channel_details(channel_ids)

    eligible = []

    for video in candidates:
        channel_id = video["snippet"]["channelId"]

        if channel_id in channels:
            eligible.append(video)

    print("Видео на подходящих небольших каналах:", len(eligible))

    # Group candidates by channel.
    channel_candidates = {}

    for video in eligible:
        channel_id = video["snippet"]["channelId"]

        channel_candidates.setdefault(
            channel_id, []
        ).append(video)

    # Analyze channels with the strongest preliminary signals first.
    def preliminary_score(video):
        channel_id = video["snippet"]["channelId"]
        subscribers = channels[channel_id]["subscribers"]
        views = int(
            video.get("statistics", {}).get("viewCount", 0)
        )

        return (
            views / max(subscribers, 1),
            views
        )

    ordered_channels = sorted(
        channel_candidates.keys(),
        key=lambda channel_id: max(
            preliminary_score(video)
            for video in channel_candidates[channel_id]
        ),
        reverse=True
    )

    selected_channels = ordered_channels[
        :MAX_CHANNELS_TO_ANALYZE
    ]

    results = []

    for number, channel_id in enumerate(selected_channels, 1):
        channel = channels[channel_id]

        print(
            f"\nАнализ канала {number}/{len(selected_channels)}: "
            f"{channel['title']} "
            f"({channel['subscribers']} подписчиков)"
        )

        # Exclude only candidate videos from THIS channel.
        own_candidate_ids = {
            video["id"]
            for video in channel_candidates[channel_id]
        }

        try:
            history = get_channel_history(
                channel_id,
                channel["uploads"],
                own_candidate_ids
            )

            print(
                f"Исторических длинных видео: {len(history)}"
            )

            for video in channel_candidates[channel_id]:
                analysis = analyze_candidate(
                    video,
                    channel,
                    history
                )

                if analysis["tier_order"] < 99:
                    analysis["queries"] = list(
                        found.get(video["id"], set())
                    )

                    results.append(analysis)

        except YouTubeAPIError as error:
            print("Ошибка истории канала:", error)

            if error.reason in (
                "quotaExceeded",
                "dailyLimitExceeded"
            ):
                print("Квота закончилась во время анализа.")
                break

        except Exception as error:
            print("Ошибка анализа канала:", error)

    # Rank by anomaly first, then reach and velocity.
    results.sort(
        key=lambda item: (
            item["tier_order"],
            not item["preferred"],
            -(item["outlier"] or 0),
            -item["views_per_day"],
            -item["views_per_sub"],
            -item["views"]
        )
    )

    report_results = results[:MAX_REPORT_RESULTS]

    print("\n" + "=" * 60)
    print("РЕЗУЛЬТАТ")
    print("Кандидатов с аномалией:", len(results))
    print("Отправляем в Telegram:", len(report_results))
    print("=" * 60)

    success = send_report(report_results, diagnostics)

    if success:
        for item in report_results:
            sent.add(item["video_id"])

        save_sent_videos(sent)

        print("Telegram report sent successfully.")
    else:
        print("Отчёт не отправлен. История не обновлена.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("\nКРИТИЧЕСКАЯ ОШИБКА:", error)
        raise
