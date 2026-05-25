from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8123"))
GATEWAY_URL = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = "1.0.3"
CORS_ALLOW_ORIGIN = os.getenv("CORS_ALLOW_ORIGIN", "")


def seconds_to_text(seconds: Any) -> str:
    if seconds is None:
        return "暂无"
    total = int(round(float(seconds)))
    hours = total // 3600
    minutes = (total % 3600) // 60
    if hours > 0:
        return f"{hours}小时{minutes}分钟"
    return f"{minutes}分钟"


def hours_text(seconds: Any) -> str:
    if seconds is None:
        return "0小时"
    hours = int(round(float(seconds) / 3600))
    return f"{hours}小时"


def percent_text(value: Any) -> str:
    if value is None:
        return "暂无"
    return f"{round(float(value) * 100, 1)}%"


def compact_percent_text(value: Any) -> str:
    if value is None:
        return "暂无"
    pct = round(abs(float(value) * 100), 1)
    trend = "增长" if float(value) >= 0 else "下降"
    return f"{trend}{pct}%"


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def stat_map(stats: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if not isinstance(stats, list):
        return result
    for item in stats:
        if not isinstance(item, dict):
            continue
        name = str(item.get("stat") or "").strip()
        value = str(item.get("counts") or "").strip()
        if name:
            result[name] = value
    return result


def shelf_total_entries(shelf: dict[str, Any]) -> int:
    books = shelf.get("books", []) or []
    albums = shelf.get("albums", []) or []
    return len(books) + len(albums) + (1 if shelf.get("mp") else 0)


def shelf_private_entries(shelf: dict[str, Any]) -> int:
    books = shelf.get("books", []) or []
    albums = shelf.get("albums", []) or []
    return (
        sum(1 for book in books if book.get("secret") == 1)
        + sum(1 for album in albums if album.get("albumInfoExtra", {}).get("secret") == 1)
        + (1 if shelf.get("mp") else 0)
    )


def parse_book_title(item: dict[str, Any]) -> str:
    if item.get("book"):
        return item["book"].get("title", "")
    if item.get("albumInfo"):
        return item["albumInfo"].get("name", "")
    return item.get("title", "")


def parse_book_id(item: dict[str, Any]) -> str | None:
    if item.get("book"):
        return item["book"].get("bookId")
    if item.get("bookInfo"):
        return item["bookInfo"].get("bookId")
    return item.get("bookId")


def post_weread(api_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        GATEWAY_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(raw or f"微信读书接口请求失败: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接微信读书接口: {exc.reason}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("微信读书接口返回了无法解析的数据") from exc

    if "upgrade_info" in data:
        message = data["upgrade_info"].get("message", "技能版本需要升级")
        raise RuntimeError(message)
    if safe_int(data.get("errcode"), 0) != 0:
        raise RuntimeError(data.get("errmsg") or data.get("error") or "微信读书接口返回错误")
    return data


def fetch_report_source(api_key: str) -> dict[str, Any]:
    base_calls = {
        "overall": {"api_name": "/readdata/detail", "mode": "overall", "skill_version": SKILL_VERSION},
        "annual": {"api_name": "/readdata/detail", "mode": "annually", "skill_version": SKILL_VERSION},
        "monthly": {"api_name": "/readdata/detail", "mode": "monthly", "skill_version": SKILL_VERSION},
        "weekly": {"api_name": "/readdata/detail", "mode": "weekly", "skill_version": SKILL_VERSION},
        "shelf": {"api_name": "/shelf/sync", "skill_version": SKILL_VERSION},
        "recommend": {"api_name": "/book/recommend", "count": 12, "skill_version": SKILL_VERSION},
    }
    data = {name: post_weread(api_key, payload) for name, payload in base_calls.items()}

    source_books = []
    seen_book_ids = set()
    for item in data["overall"].get("readLongest", []):
        book_id = parse_book_id(item)
        title = parse_book_title(item)
        if not book_id or not title or book_id in seen_book_ids:
            continue
        source_books.append(
            {
                "bookId": book_id,
                "title": title,
                "author": item.get("book", {}).get("author", ""),
                "category": item.get("book", {}).get("category", ""),
                "readTime": item.get("readTime", 0),
            }
        )
        seen_book_ids.add(book_id)
        if len(source_books) >= 3:
            break

    similars = []
    for source in source_books:
        try:
            result = post_weread(
                api_key,
                {
                    "api_name": "/book/similar",
                    "bookId": source["bookId"],
                    "count": 8,
                    "skill_version": SKILL_VERSION,
                },
            )
            similars.append({"source": source, "data": result})
        except RuntimeError:
            continue

    data["similarSeeds"] = source_books
    data["similars"] = similars
    return data


def infer_interest_tags(
    top_categories: list[str],
    top_authors: list[str],
    top_titles: list[str],
) -> list[str]:
    corpus = " | ".join(top_categories + top_authors + top_titles)
    rules = [
        ("日本文学", ["三岛由纪夫", "川端", "太宰", "村上", "芥川", "夏目", "谷崎", "吉本"]),
        ("拉美文学", ["博尔赫斯", "马尔克斯", "略萨", "科塔萨尔", "波拉尼奥", "聂鲁达"]),
        ("心理学", ["荣格", "弗洛伊德", "阿德勒", "心理"]),
        ("悬疑推理", ["悬疑", "推理", "福尔摩斯", "东野", "阿加莎"]),
        ("科幻叙事", ["科幻", "刘慈欣", "机器人", "太空", "未来"]),
        ("武侠经典", ["古龙", "金庸", "梁羽生", "武侠"]),
        ("社会现实", ["社会小说", "社会文化", "政治军事", "现实"]),
        ("外国文学", ["外国文学", "译文"]),
        ("科学人文", ["科学技术", "科学科普", "自然科学", "结构"]),
    ]

    tags = []
    for tag, keywords in rules:
        if any(keyword in corpus for keyword in keywords):
            tags.append(tag)

    if not tags:
        if top_categories:
            tags.extend(cat.split("-")[-1] for cat in top_categories[:3])
        else:
            tags.append("泛阅读")
    return tags[:5]


def build_interest_candidates(source: dict[str, Any]) -> list[dict[str, Any]]:
    overall = source["overall"]
    shelf = source["shelf"]
    recommend = source["recommend"]

    shelf_ids = {str(book.get("bookId")) for book in shelf.get("books", []) if book.get("bookId")}
    preferred_categories = [item.get("categoryTitle", "") for item in overall.get("preferCategory", []) if item.get("categoryTitle")]
    shelf_categories = [book.get("category", "") for book in shelf.get("books", []) if book.get("category")]
    category_roots = {
        category.split("-")[0].strip()
        for category in preferred_categories + shelf_categories
        if category
    }
    preferred_authors = [item.get("name", "") for item in overall.get("preferAuthor", []) if item.get("name")]
    top_titles = [parse_book_title(item) for item in overall.get("readLongest", []) if parse_book_title(item)]
    interest_tags = infer_interest_tags(preferred_categories[:6], preferred_authors[:5], top_titles[:8])

    candidates: dict[str, dict[str, Any]] = {}

    def author_matches(author_name: str) -> bool:
        normalized = re.sub(r"\s+", "", author_name or "")
        if not normalized:
            return False
        for preferred in preferred_authors:
            preferred_normalized = re.sub(r"\s+", "", preferred or "")
            if len(preferred_normalized) < 2:
                continue
            if normalized == preferred_normalized:
                return True
            if len(preferred_normalized) >= 4 and (
                preferred_normalized in normalized or normalized in preferred_normalized
            ):
                return True
        return False

    def add_candidate(book: dict[str, Any], source_label: str, source_title: str = "") -> None:
        book_id = str(book.get("bookId") or "")
        title = (book.get("title") or "").strip()
        if not title:
            return
        unique_key = book_id or f"{title}|{book.get('author', '')}"
        if book_id and book_id in shelf_ids:
            return

        category = book.get("category", "") or ""
        author = book.get("author", "") or ""
        score = 0
        reasons = []

        if source_label == "personal":
            score += 3
            reasons.append("也出现在你的个性化推荐里")

        if source_label == "similar" and source_title:
            score += 4
            reasons.append(f"和你读得很投入的《{source_title}》气质接近")

        matched_roots = [root for root in category_roots if root and root in category]
        if matched_roots:
            score += 2
            reasons.append(f"延续你对{matched_roots[0]}的阅读兴趣")

        if author_matches(author):
            score += 4
            reasons.append("命中了你长期偏爱的作者线")

        book_corpus = f"{title} {author} {category}"
        matched_tags = [tag for tag in interest_tags if tag and (tag in book_corpus or any(part in book_corpus for part in tag.split()))]
        if matched_tags:
            score += 2
            reasons.append(f"符合你偏爱的{matched_tags[0]}阅读线")

        # 给高质量候选一点兜底分，避免出现全部低分的情况
        score += 1

        existing = candidates.get(unique_key)
        if existing:
            existing["score"] += score
            existing["reasons"].extend(reasons)
            return

        candidates[unique_key] = {
            "bookId": book_id,
            "title": title,
            "author": author,
            "category": category or "未标注分类",
            "score": score,
            "reasons": reasons,
        }

    for book in recommend.get("books", []):
        add_candidate(book, "personal")

    for similar_group in source.get("similars", []):
        seed_title = similar_group["source"].get("title", "")
        raw_books = similar_group.get("data", {}).get("booksimilar", {}).get("books", [])
        for item in raw_books:
            info = item.get("book", {}).get("bookInfo", {})
            if info:
                add_candidate(info, "similar", seed_title)

    ranked = sorted(
        candidates.values(),
        key=lambda item: (-item["score"], item["title"]),
    )

    result = []
    for item in ranked[:6]:
        unique_reasons = []
        for reason in item["reasons"]:
            if reason not in unique_reasons:
                unique_reasons.append(reason)
        result.append(
            {
                "title": item["title"],
                "author": item["author"] or "作者信息未显示",
                "category": item["category"],
                "reason": "；".join(unique_reasons[:3]) or "和你的阅读偏好匹配度较高",
            }
        )
    return result


def build_supplement_books() -> list[dict[str, str]]:
    return [
        {
            "title": "《置身事内》",
            "reason": "补现实经济结构感。适合把人物与社会的阅读兴趣，推进到制度与资源分配层面。",
        },
        {
            "title": "《中国历代政治得失》",
            "reason": "补历史骨架。篇幅不重，但很适合搭起理解中国制度演变的底盘。",
        },
        {
            "title": "《学会提问》",
            "reason": "补方法论。能把阅读中的敏感和直觉，转成更稳定的判断与辨别能力。",
        },
        {
            "title": "《叫魂》",
            "reason": "补历史与社会心理的结合视角，既有人物张力，也有制度观察，和你的口味比较顺。",
        },
        {
            "title": "《万物解释者》或《打开一颗心》",
            "reason": "补科学通识。保留可读性，不会一下把补课变成负担。",
        },
    ]


def build_portrait(source: dict[str, Any]) -> list[dict[str, str]]:
    overall = source["overall"]
    shelf = source["shelf"]
    yearly = source["annual"]

    total_days = safe_int(overall.get("readDays"))
    text_rate = overall.get("readRate")
    categories = overall.get("preferCategory", [])
    top_category = categories[0].get("categoryTitle", "文学") if categories else "综合阅读"

    return [
        {
            "title": "长期型读者",
            "desc": f"累计 {total_days} 个阅读日，阅读已经是稳定生活习惯，不是阶段性冲动。",
        },
        {
            "title": "主轴很清楚",
            "desc": f"当前最强主线落在{top_category}，说明你的阅读审美和兴趣方向长期稳定。",
        },
        {
            "title": "偏深读，不偏刷屏",
            "desc": f"文字阅读占比 {text_rate}% ，更像真正坐下来消化内容，而不是只追求信息密度。",
        },
        {
            "title": "会给自己留私人空间",
            "desc": f"书架总条目 {shelf_total_entries(shelf)} 个，其中有部分私密条目，阅读边界感很清楚。",
        },
        {
            "title": "今年在调整节奏",
            "desc": f"今年已有 {safe_int(yearly.get('readDays'))} 个阅读日，但整体速度比上一周期放缓，更像在做阅读节奏重组。",
        },
    ]


def build_questions(source: dict[str, Any]) -> list[dict[str, str]]:
    overall = source["overall"]
    annual = source["annual"]
    monthly = source["monthly"]
    shelf = source["shelf"]
    overall_stats = stat_map(overall.get("readStat"))

    return [
        {
            "q": "我是不是读得很多，但结构有点偏？",
            "a": "是。你的强项明显集中在文学、社会小说、悬疑和叙事类阅读，审美和感受力很强，但能搭骨架的历史、社会科学、方法论仍然不够突出。",
        },
        {
            "q": "我最近是不是慢下来了？",
            "a": f"是。今年累计约 {hours_text(annual.get('totalReadTime'))}，本月约 {hours_text(monthly.get('totalReadTime'))}，月度日均较上期 {compact_percent_text(monthly.get('compare'))}，阅读明显进入了缓冲期。",
        },
        {
            "q": "我的阅读更像深读还是收藏型输入？",
            "a": f"两者都有。你已经读完 {overall_stats.get('读完', '不少')}，也写下 {overall_stats.get('笔记', '很多')}；但书架可见条目也达到 {shelf_total_entries(shelf)} 个，说明收藏冲动开始影响注意力分配。",
        },
    ]


def build_strengths(source: dict[str, Any]) -> list[str]:
    overall = source["overall"]
    categories = overall.get("preferCategory", [])
    overall_stats = stat_map(overall.get("readStat"))
    top_category = categories[0].get("categoryTitle", "文学") if categories else "文学"
    second_category = categories[1].get("categoryTitle", "社会小说") if len(categories) > 1 else "社会小说"

    return [
        f"叙事理解力强：`{top_category}`长期是阅读主轴，说明你对人物、语言和结构天然敏感。",
        f"现实感受力好：`{second_category}`这条线比较稳，说明你擅长从作品里感知真实社会。",
        f"阅读耐力扎实：累计 {hours_text(overall.get('totalReadTime'))} 的阅读时长，不是靠短期冲刺堆出来的。",
        f"思考痕迹明显：{overall_stats.get('笔记', '大量')} 笔记说明你不是只读过，而是在持续回应内容。",
        "开始跨界补课：科学、心理、社会等主题已经出现，说明你有把兴趣阅读升级成结构阅读的基础。",
    ]


def build_blindspots(source: dict[str, Any]) -> list[str]:
    shelf = source["shelf"]
    monthly = source["monthly"]
    return [
        "历史和宏观框架偏弱：世界史、中国近现代史这类搭背景板的知识线还不够强。",
        "社会科学体系感不足：你会碰相关主题，但还没有形成稳定、连续的知识带。",
        "方法论储备偏薄：逻辑、统计、研究方法这类帮助辨别真伪的工具书存在感不高。",
        f"近期节奏偏松：本月阅读约 {hours_text(monthly.get('totalReadTime'))}，如果没有主动设计节奏，很容易继续下滑。",
        f"书架负担偏大：当前可见条目 {shelf_total_entries(shelf)} 个，决策疲劳会慢慢变重。",
    ]


def build_focus_areas() -> list[dict[str, Any]]:
    return [
        {"name": "经济学与商业常识", "reason": "补判断力", "score": 92},
        {"name": "历史大框架", "reason": "补时代坐标", "score": 88},
        {"name": "社会学与政治学入门", "reason": "补结构视角", "score": 84},
        {"name": "逻辑、统计与研究方法", "reason": "补辨别力", "score": 80},
        {"name": "自然科学通识与科技史", "reason": "补世界模型", "score": 76},
    ]


def build_action_plan(source: dict[str, Any]) -> list[str]:
    overall = source["overall"]
    overall_stats = stat_map(overall.get("readStat"))
    return [
        "先定一个月主题：下一阶段只补 1 条主线，比如“历史框架”或“经济学入门”，不要同时开太多坑。",
        "把选书比例改成 2:1：每读 2 本兴趣书，搭 1 本结构型补课书，让补课更容易长期坚持。",
        f"压缩新增冲动：在新增书之前先完成 1 本在读书，避免 {overall_stats.get('读过', '大量')} 输入把注意力打散。",
        "固定高匹配时段：优先把下午和夜晚留给长内容，每周至少留 3 次、每次 30 到 40 分钟的深阅读窗口。",
        "把笔记变成输出：每读完一本，只整理 3 句话，我学到了什么、我不同意什么、它改变了我什么。",
    ]


def build_diagnosis(source: dict[str, Any]) -> str:
    overall = source["overall"]
    monthly = source["monthly"]
    return (
        "你是典型的文学驱动型深读者：阅读耐力强、做笔记习惯好、审美与叙事感受力在线；"
        f"但最近阅读节奏进入缓冲期，本月约 {hours_text(monthly.get('totalReadTime'))}，"
        "下一步最值得做的，不是读更多，而是把兴趣阅读慢慢升级成结构化补课。"
    )


def analyze_report(source: dict[str, Any]) -> dict[str, Any]:
    overall = source["overall"]
    annual = source["annual"]
    monthly = source["monthly"]
    weekly = source["weekly"]
    shelf = source["shelf"]
    overall_stats = stat_map(overall.get("readStat"))

    shelf_total = shelf_total_entries(shelf)
    top_categories = [item.get("categoryTitle", "") for item in overall.get("preferCategory", []) if item.get("categoryTitle")]
    top_authors = [item.get("name", "") for item in overall.get("preferAuthor", []) if item.get("name")]
    top_titles = [parse_book_title(item) for item in overall.get("readLongest", []) if parse_book_title(item)]
    interest_tags = infer_interest_tags(top_categories[:6], top_authors[:5], top_titles[:8])

    return {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "privacyNote": "仅展示聚合统计、偏好和推荐结果，不展示完整书架与敏感笔记原文。",
        "stats": {
            "totalReadTime": hours_text(overall.get("totalReadTime")),
            "readDays": str(safe_int(overall.get("readDays"))),
            "booksRead": overall_stats.get("读过", "暂无"),
            "booksFinished": overall_stats.get("读完", "暂无"),
            "notesCount": overall_stats.get("笔记", "暂无"),
            "yearReadTime": hours_text(annual.get("totalReadTime")),
            "monthReadTime": hours_text(monthly.get("totalReadTime")),
            "weekReadTime": seconds_to_text(weekly.get("totalReadTime")),
            "textReadRate": f"{safe_int(overall.get('readRate'))}%",
            "preferTimeWord": overall.get("preferTimeWord") or "阅读时段分布不足以形成稳定结论",
            "shelfTotal": str(shelf_total),
            "privateCount": str(shelf_private_entries(shelf)),
            "monthCompare": compact_percent_text(monthly.get("compare")),
            "weekRank": weekly.get("rank", {}).get("text") or "本周暂无排行信息",
        },
        "diagnosis": build_diagnosis(source),
        "portrait": build_portrait(source),
        "questions": build_questions(source),
        "strengths": build_strengths(source),
        "blindspots": build_blindspots(source),
        "focusAreas": build_focus_areas(),
        "interestTags": interest_tags,
        "interestBooks": build_interest_candidates(source),
        "supplementBooks": build_supplement_books(),
        "actionPlan": build_action_plan(source),
    }


class RequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._write_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _write_cors_headers(self) -> None:
        if not CORS_ALLOW_ORIGIN:
            return
        self.send_header("Access-Control-Allow-Origin", CORS_ALLOW_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._write_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            self.path = "/weread_easy_report.html"
        if self.path == "/health":
            self._send_json({"ok": True, "service": "weread-report"})
            return
        return super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/report":
            self._send_json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)
            return

        content_length = safe_int(self.headers.get("Content-Length"), 0)
        try:
            raw_body = self.rfile.read(content_length).decode("utf-8")
            data = json.loads(raw_body or "{}")
        except json.JSONDecodeError:
            self._send_json({"error": "请求体不是合法 JSON"}, HTTPStatus.BAD_REQUEST)
            return

        api_key = str(data.get("key") or "").strip()
        if not re.fullmatch(r"wrk-[A-Za-z0-9_-]{10,}", api_key):
            self._send_json({"error": "请输入合法的微信读书 key"}, HTTPStatus.BAD_REQUEST)
            return

        try:
            report = analyze_report(fetch_report_source(api_key))
        except RuntimeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return
        except Exception as exc:  # pragma: no cover
            self._send_json({"error": f"生成报告失败: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self._send_json({"ok": True, "report": report})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    print(f"WeRead report server running at http://{HOST}:{PORT}/weread_easy_report.html")
    server.serve_forever()


if __name__ == "__main__":
    main()
