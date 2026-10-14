import os
import requests
import pandas as pd

YT_API_KEY = os.environ.get("YT_API_KEY")
TG_TOKEN = os.environ.get("TG_TOKEN")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID")

NICHES = [
    "find the odd one out colors",
    "toddler learning colors objects"
]

def search_youtube_videos(query):
    url = "https://www.googleapis.com/youtube/v3/search"
    params = {
        'part': 'snippet',
        'q': query,
        'type': 'video',
        'order': 'relevance',
        'maxResults': 10,
        'relevanceLanguage': 'en',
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
        'disable_web_page_preview': True
    }
    res = requests.post(url, data=payload)
    print("Ответ от сервера Telegram:", res.text) # Теперь мы точно увидим, если Телеграм ругается!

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
            views = get_video_views(video_id)
            
            if views >= 100:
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
        
        # Убрали Markdown, чтобы Телеграм не блокировал текст из-за странных символов
        msg = "ТЕСТОВЫЙ ЗАПУСК (Без фильтров):\n\n"
        for _, row in df.head(10).iterrows():
            msg += f"Канал: {row['Канал']} (Subs: {row['Подписчики']})\n"
            msg += f"Просмотры: {row['Просмотры видео']}\n"
            msg += f"Смотреть видео: {row['Ссылка']}\n\n"
            
        send_telegram_message(msg)
        print("Скрипт завершил работу!")
    else:
        print("Ничего не найдено даже без фильтров.")

if __name__ == "__main__":
    main()
