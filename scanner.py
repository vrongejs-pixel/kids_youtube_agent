# -*- coding: utf-8 -*-
"""EXPOSED Martial Arts Annual Demand Finder"""
import os, re, json, html, time, statistics, datetime as dt
import requests

VERSION = "MARTIAL ARTS ANNUAL DEMAND FINDER 3.1"
YT = "https://www.googleapis.com/youtube/v3"
KEY = os.getenv("YT_API_KEY")
TG_TOKEN = os.getenv("TG_TOKEN")
TG_CHAT = os.getenv("TG_CHAT_ID")
STATE = "exposed_sent_videos.json"
DAYS, MIN_SUBS, MAX_SUBS = 365, 10000, 500000
MIN_SEC, MAX_SEC = 480, 1200
MIN_VIEWS, MIN_VPD, MIN_VPS, MIN_OUTLIER = 15000, 50, 0.5, 1.5
MAX_CHANNELS, MAX_RESULTS = 50, 20
NOW = dt.datetime.now(dt.timezone.utc)
AFTER = (NOW - dt.timedelta(days=DAYS)).isoformat(timespec="seconds").replace("+00:00", "Z")
S = requests.Session()

QUERIES = [
 "martial arts documentary full story", "karate master real story documentary",
 "kyokushin karate brutal training documentary", "Mas Oyama untold story documentary",
 "Bruce Lee martial arts true story documentary", "Jeet Kune Do fighting style explained",
 "Wing Chun real fight analysis documentary", "kung fu master incredible skills documentary",
 "Shaolin monks extreme training documentary", "Muay Thai fighter documentary",
 "kickboxing champion comeback story documentary", "boxing technique that changed fighting",
 "MMA fighter unbelievable performance documentary", "UFC martial arts technique breakdown",
 "Sanda vs karate real fight comparison", "karate vs boxing real fight analysis",
 "judo techniques in real fights documentary", "taekwondo knockout technique analysis",
 "traditional martial arts tested in MMA", "martial arts myths debunked documentary",
 "most effective martial arts styles tested", "rare martial arts techniques explained",
 "forgotten martial arts masters true story", "legendary fighter training methods",
 "inside the world of combat sports documentary", "why this martial arts technique works",
 "old school karate training vs modern MMA", "real street fight martial arts analysis",
 "martial arts challenge sparring experiment", "famous martial arts fight breakdown",
 "Japanese karate history and masters", "Chinese martial arts history and masters",
 "Muay Thai vs kickboxing comparison", "boxing vs karate real combat comparison",
 "unusual fighting style explained", "martial arts fighter nobody expected to win",
 "how elite fighters train documentary", "the science of punching power martial arts",
 "martial arts legend facts and myths", "combat sports rising fighters story",
 "martial arts investigation documentary untold facts",
 "martial arts controversy investigation explained",
 "fighter biography rise fall documentary",
 "legendary martial artist full biography documentary",
 "karate master biography real history",
 "MMA fighter biography true story documentary",
 "boxing legend biography untold story",
 "martial arts style comparison real fight test",
 "which martial art is most effective investigation",
 "Sanda vs Kyokushin full comparison",
 "karate vs boxing which is more effective",
 "Muay Thai vs karate real combat analysis",
 "traditional martial arts vs MMA investigation",
 "martial arts myths exposed fact checked",
 "banned martial arts techniques history",
 "secret techniques martial arts tested",
 "famous martial arts rivalries documentary",
 "real fight that changed martial arts history",
 "forgotten fighters untold biography",
 "martial arts school origins history documentary",
 "combat sports corruption controversy investigation",
 "martial arts master mysterious death investigation",
 "how martial arts styles evolved documentary",
 "fighter training methods science investigation"
]
BAD = re.compile(r"\b(find the difference|hidden object|hidden objects|quiz|trivia|puzzle|brain teaser|riddle|guess the|iq test|spot the|odd one out|gameplay|kids quiz|challenge\s*#?\d*)\b", re.I)
THEMES = [
 re.compile(r"\b(martial arts|combat sports|fighter|fighters|fighting style|fight style|sparring|self defense|self-defence)\b", re.I),
 re.compile(r"\b(karate|kyokushin|muay thai|kickboxing|boxing|kung fu|wing chun|shaolin|sanda|taekwondo|judo|jiu.?jitsu|bjj|mma|mixed martial arts|jeet kune do)\b", re.I),
 re.compile(r"\b(black belt|martial arts master|karate master|kung fu master|dojo|kata|kumite|knockout|grappling|wrestling|submission|combat technique)\b", re.I),
 re.compile(r"\b(bruce lee|mas oyama|masutatsu oyama|ip man|mike tyson|anderson silva|jon jones|fedor emelianenko|george foreman)\b", re.I)
]

def api(endpoint, **params):
    if not KEY: raise RuntimeError("YT_API_KEY is missing")
    params["key"] = KEY
    r = S.get(f"{YT}/{endpoint}", params=params, timeout=40)
    data = r.json()
    if r.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        reason = (err.get("errors") or [{}])[0].get("reason", "")
        raise RuntimeError(f"YouTube API {r.status_code}: {err.get('message', r.text[:200])} [{reason}]")
    return data

def duration_seconds(value):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    return int(m.group(1) or 0)*3600 + int(m.group(2) or 0)*60 + int(m.group(3) or 0) if m else 0

def age_days(value):
    try: d = dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    except Exception: return 999
    return max((NOW-d).total_seconds()/86400, .1)

def load_sent():
    try:
        with open(STATE, encoding="utf-8") as f: return set(json.load(f))
    except Exception: return set()

def save_sent(ids):
    with open(STATE, "w", encoding="utf-8") as f: json.dump(list(ids)[-5000:], f)

def daily_queries():
    start = (NOW.date().toordinal()*10) % len(QUERIES)
    rotated = QUERIES[start:] + QUERIES[:start]
    return rotated[:12]

def search():
    found = {}
    for q in daily_queries():
        data = api("search", part="id", q=q, type="video", order="viewCount",
                   publishedAfter=AFTER, maxResults=50, relevanceLanguage="en")
        for x in data.get("items", []):
            vid = x.get("id", {}).get("videoId")
            if vid: found[vid] = q
        time.sleep(.15)
    return found

def batched(items, size=50):
    items = list(items)
    for i in range(0, len(items), size): yield items[i:i+size]

def details(ids):
    out = []
    for batch in batched(ids):
        out += api("videos", part="snippet,statistics,contentDetails", id=",".join(batch)).get("items", [])
    return out

def channels(ids):
    out = {}
    for batch in batched(ids):
        for c in api("channels", part="snippet,statistics,contentDetails", id=",".join(batch)).get("items", []):
            st, sn, cd = c.get("statistics",{}), c.get("snippet",{}), c.get("contentDetails",{})
            if st.get("hiddenSubscriberCount"): continue
            subs = int(st.get("subscriberCount",0))
            if not MIN_SUBS <= subs <= MAX_SUBS: continue
            out[c["id"]] = {"name":sn.get("title","Unknown"), "subs":subs,
                            "uploads":cd.get("relatedPlaylists",{}).get("uploads","")}
    return out

def history(playlist, exclude):
    if not playlist: return []
    ids, token = [], None
    for _ in range(3):
        p = {"part":"contentDetails", "playlistId":playlist, "maxResults":50}
        if token: p["pageToken"] = token
        data = api("playlistItems", **p)
        ids.extend(x.get("contentDetails",{}).get("videoId") for x in data.get("items",[]))
        token = data.get("nextPageToken")
        if len(ids) >= 150 or not token: break
    ids = [x for x in ids if x and x not in exclude]
    rows = []
    for v in details(ids):
        sec = duration_seconds(v.get("contentDetails",{}).get("duration"))
        if MIN_SEC <= sec <= MAX_SEC:
            rows.append(int(v.get("statistics",{}).get("viewCount",0)))
        if len(rows) >= 20: break
    return rows

def classify(v, ch, med, hist_n):
    sn, st, cd = v.get("snippet",{}), v.get("statistics",{}), v.get("contentDetails",{})
    title, desc = sn.get("title",""), sn.get("description","")
    channel = ch["name"]
    text = title + " " + desc[:2500] + " " + channel
    if BAD.search(title + " " + desc[:1000] + " " + channel): return None
    if not any(p.search(text) for p in THEMES): return None
    views = int(st.get("viewCount",0)); subs = ch["subs"]
    age = age_days(sn.get("publishedAt",""))
    sec = duration_seconds(cd.get("duration"))
    vpd = views / max(age,1); vps = views/max(subs,1)
    outlier = views/med if med > 0 else 0
    if not (MIN_SEC <= sec <= MAX_SEC and age <= DAYS and views >= MIN_VIEWS
            and vpd >= MIN_VPD and vps >= MIN_VPS and hist_n >= 8
            and outlier >= MIN_OUTLIER): return None
    score = min(30, outlier*3) + min(20, vps*2) + min(20, vpd/500) + min(15, views/100000) + 15
    return {"title":title, "channel":channel, "subs":subs, "views":views,
            "median":int(med), "outlier":round(outlier,1), "vps":round(vps,1),
            "vpd":int(vpd), "age":int(age), "duration":f"{sec//60}:{sec%60:02d}",
            "history":hist_n, "score":round(score), "url":"https://youtu.be/"+v["id"],
            "id":v["id"]}

def send(text):
    if not TG_TOKEN or not TG_CHAT: raise RuntimeError("Telegram secrets are missing")
    r = S.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
               data={"chat_id":TG_CHAT,"text":text,"parse_mode":"HTML",
                     "disable_web_page_preview":True}, timeout=40)
    data = r.json()
    if not data.get("ok"): raise RuntimeError(f"Telegram error: {data}")
    return True

def main():
    print(VERSION, NOW.isoformat())
    sent = load_sent()
    found = search()
    print("Search IDs:", len(found))
    if not found:
        send(f"🔎 <b>{VERSION}</b>\nПо сегодняшним поисковым запросам за последние 12 месяцев видео-кандидаты не найдены. Это не доказывает отсутствие подходящих тем.")
        return
    videos = [v for v in details(found) if v["id"] not in sent]
    candidates = []
    for v in videos:
        sn, cd = v.get("snippet",{}), v.get("contentDetails",{})
        if age_days(sn.get("publishedAt","")) <= DAYS and MIN_SEC <= duration_seconds(cd.get("duration")) <= MAX_SEC:
            candidates.append(v)
    chs = channels({v["snippet"]["channelId"] for v in candidates})
    grouped = {}
    for v in candidates:
        cid = v["snippet"]["channelId"]
        if cid in chs: grouped.setdefault(cid, []).append(v)
    ranked = sorted(grouped, key=lambda cid:max(int(v.get("statistics",{}).get("viewCount",0))/max(chs[cid]["subs"],1) for v in grouped[cid]), reverse=True)[:MAX_CHANNELS]
    results = []
    for i, cid in enumerate(ranked,1):
        ch = chs[cid]
        own = {v["id"] for v in grouped[cid]}
        hist = history(ch["uploads"], own)
        print(f"{i}/{len(ranked)} {ch['name']}: history={len(hist)}")
        if len(hist) < 8: continue
        med = statistics.median(hist)
        for v in grouped[cid]:
            item = classify(v,ch,med,len(hist))
            if item: results.append(item)
    results.sort(key=lambda x:(x["score"],x["outlier"],x["vpd"]), reverse=True)
    results = results[:MAX_RESULTS]
    if not results:
        send(f"🔎 <b>{VERSION}</b>\n\nПодходящих EXPOSED-кандидатов сегодня не найдено.\nПроверено видео: {len(videos)}\nКаналов с допустимым числом подписчиков: {len(grouped)}\nФильтры: последние 12 месяцев; 8–20 минут; 10k–500k подписчиков; от 15k просмотров; от 0.5 просмотра/подписчик; от 50 просмотров/день; результат выше медианы канала от 1.5x; история от 8 длинных видео.")
        return
    head = f"🎬 <b>{VERSION}</b>\nДата: {NOW:%d.%m.%Y}\nКандидатов: {len(results)}\n\n"
    blocks = [head]
    for n,x in enumerate(results,1):
        title, channel = html.escape(x["title"]), html.escape(x["channel"])
        blocks.append(f"<b>{n}. {title}</b>\nКанал: {channel}\nПодписчики: {x['subs']:,}\nПросмотры: <b>{x['views']:,}</b>\nМедиана канала: {x['median']:,}\nАномалия: <b>x{x['outlier']}</b>\nПросмотры/подписчик: {x['vps']}x\nПросмотров/день: {x['vpd']:,}\nВозраст: {x['age']} дн. | Длительность: {x['duration']}\nИстория: {x['history']} видео | Оценка: {x['score']}/100\n<a href=\"{x['url']}\">ОТКРЫТЬ ВИДЕО</a>\n──────────────\n")
    message = ""
    for block in blocks:
        if len(message)+len(block) > 3800:
            send(message); message=""
        message += block
    if message: send(message)
    sent.update(x["id"] for x in results)
    save_sent(sent)
    print("Report sent:",len(results))

if __name__ == "__main__":
    main()
