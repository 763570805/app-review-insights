import requests
import json

APP_ID = "839285684"
COUNTRY = "cn"
url = f"https://itunes.apple.com/{COUNTRY}/rss/customerreviews/page=1/id={APP_ID}/sortby=mostrecent/json"

print(f"请求 URL: {url}")
resp = requests.get(url, timeout=15)
print(f"状态码: {resp.status_code}")

data = resp.json()
entries = data.get("feed", {}).get("entry", [])
print(f"返回条目数（含应用信息）: {len(entries)}")
if len(entries) > 1:
    # 第一条是应用元数据，剔除
    reviews = entries[1:]
    print(f"实际评论数: {len(reviews)}")
    # 打印第一条评论
    first = reviews[0]
    print("第一条评论:")
    print(f"  用户: {first['author']['name']['label']}")
    print(f"  评分: {first['im:rating']['label']}")
    print(f"  标题: {first['title']['label']}")
    print(f"  内容: {first['content']['label'][:100]}...")
else:
    print("没有评论数据返回，可能 App ID 错误或该区无评论")