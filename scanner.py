# -*- coding: utf-8 -*-
import datetime as dt
import json
import os
import re

import pandas as pd
import requests

YT_API_KEY = os.environ.get("YT_API_KEY")
TG_TOKEN = os.environ.get("TG_TOKEN")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID")

# Новые ниши: цвета, поиск предметов и детские истории/сказки
NICHES = [
    "find the odd one out colors",
    "toddler learning colors objects",
    "bedtime stories for kids animation",
    "moral stories for children english"
]

MAX_SUBS = 5000
MIN_VIEWS = 10000
MIN_OUTLIER_SCORE = 10.0  # Просмотры минимум в 10 раз больше медианы / базы
SENT_FILE = "sent_videos.json"
BASE = "https://www.googleapis.com/youtube/v3"
NOW = dt.datetime.now(dt.timezone.utc)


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
