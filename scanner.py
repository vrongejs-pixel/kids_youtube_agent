import os
import requests
import pandas as pd

YT_API_KEY = os.environ.get("YT_API_KEY")
TG_TOKEN = os.environ.get("TG_TOKEN")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID")

# Поисковые запросы под детскую нишу и интерактивные игры с цветами
NICHES = [
    "find the odd one out colors",
    "toddler learning colors objects",
    "odd one out educational video for kids",
    "learn colors for toddlers sorting"
]

def search_youtube_videos(query):
    url = "https://www.googleapis.com/youtube/v3/search"
    params = {
        'part': 'snippet',
        'q': query,
        'type': 'video',
        'order': 'relevance',
        'publishedAfter': '2026-08-01T00:00:00Z',
        'maxResults': 50,
        'relevanceLanguage': 'en',
        'regionCode': 'US',
        'key': YT_API_KEY
    }
    response = requests.get(url, params=params)
    if response.status_code == 200:
        return response.json().get('items', [])
    return []

def get_video_views(video_id):
    url = "https://www.googleapis.com/youtube/v3/videos"
    params = {
        'part': 'statistics',
        'id': video_id,
        'key': YT_API_KEY
    }
    response = requests.get(url, params=params)
    if response.status_code == 200:
        items = response.json().get('items', [])
        if items:
            return int(items[0]['statistics'].get('viewCount', 0))
    return 0

def get_channel_info(channel_id):
    url = "https://www.googleapis.com/youtube/v3/channels"
    params = {
        'part': 'statistics,snippet',
        'id': channel_id,
        'key': YT_API_KEY
    }
    response = requests.get(url, params=params)
    if response.status_code == 200:
        items = response.json().get('items', [])
        if items:
            stat = items[0]['statistics']
            snip = items[0]['snippet']
            return {
                'channel_title': snip.get('title', ''),
                'subscribers': int(stat.get('subscriberCount', 0))
            }
    return None

def send_telegram_message(msg):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    payload = {
        'chat_id': TG_CHAT_ID,
        'text': msg,
        'parse_mode': 'Markdown',
        'disable_web_page_preview': True
    }
    requests.post(url, data=payload)

def main():
    results = []
    for niche in NICHES:
        videos = search_youtube_videos(niche)
        for item in videos:
            video_id = item['id'].get('videoId')
            if not video_id:
                continue
            channel_id = item['snippet']['channelId']
            chan_info = get_channel_info(channel_id)
            if not chan_info:
                continue
            
            subs = chan_info['subscribers']
            
            # Фильтр для маленьких детских каналов до 5000 подписчиков с аномальными просмотрами
            if subs < 5000:
                views = get_video_views(video_id)
                if views >= 10000 and views > (subs * 10):
                    results.append({
                        'Ниша': niche,
                        'Канал': chan_info['channel_title'],
                        'Подписчики': subs,
                        'Просмотры видео': views,
                        'Ссылка': f"https://youtube.com/watch?v={video_id}"
                    })

    if results:
        df = pd.DataFrame(results)
        df = df.drop_duplicates(subset=['Ссылка']).sort_values(by='Просмотры видео', ascending=False)
        msg = "🎈 *Найдены аномально выстрелившие детские видео (Цвета и игры):*\n\n"
        for _, row in df.head(10).iterrows():
            msg += f"• *Канал:* {row['Канал']} (Subs: {row['Подписчики']})\n"
            msg += f"• *Запрос:* {row['Ниша']}\n"
            msg += f"• *Просмотры:* {row['Просмотры видео']}\n"
            msg += f"• 🎬 [Смотреть видео]({row['Ссылка']})\n\n"
        send_telegram_message(msg)
        print("Отчет успешно отправлен в Telegram!")
    else:
        print("Подходящих детских каналов по заданным критериям не найдено.")

if __name__ == "__main__":
    main()
