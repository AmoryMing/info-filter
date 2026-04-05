#!/usr/bin/env python3
"""信息过滤器 MVP — Flask + SQLite + DashScope AI"""

import json
import os
import sqlite3
import time
from datetime import datetime
from contextlib import contextmanager

from flask import Flask, request, jsonify, send_file, Response
import requests

# ── 配置 ─────────────────────────────────────────────
app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "info_filter.db")

DASHSCOPE_BASE = "https://coding.dashscope.aliyuncs.com/v1"
DASHSCOPE_KEY = "os.environ.get("DASHSCOPE_API_KEY", "")"
DASHSCOPE_MODEL = "qwen3.5-plus"


# ── 数据库 ────────────────────────────────────────────
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT '',
            url TEXT DEFAULT '',
            raw_text TEXT NOT NULL,
            source TEXT DEFAULT 'paste',
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id INTEGER NOT NULL,
            level INTEGER NOT NULL DEFAULT 1,
            parent_card_id INTEGER,
            content TEXT NOT NULL,
            angle TEXT DEFAULT '',
            expanded_json TEXT DEFAULT '[]',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (article_id) REFERENCES articles(id)
        );
        CREATE TABLE IF NOT EXISTS knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id INTEGER NOT NULL,
            user_reflection TEXT NOT NULL,
            word_count INTEGER NOT NULL DEFAULT 0,
            tags_json TEXT DEFAULT '[]',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (card_id) REFERENCES cards(id)
        );
        CREATE TABLE IF NOT EXISTS dialogs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT DEFAULT '新对话',
            messages_json TEXT DEFAULT '[]',
            created_at TEXT DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS dialog_marks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dialog_id INTEGER NOT NULL,
            message_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            ai_suggested INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (dialog_id) REFERENCES dialogs(id)
        );
        CREATE TABLE IF NOT EXISTS dialog_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dialog_id INTEGER NOT NULL,
            summary TEXT NOT NULL,
            mark_ids_json TEXT DEFAULT '[]',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (dialog_id) REFERENCES dialogs(id)
        );
        CREATE TABLE IF NOT EXISTS challenges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            knowledge_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            user_response TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (knowledge_id) REFERENCES knowledge(id)
        );
        """)


def seed_data():
    """预置种子数据：2篇文章 + 5张知识卡片"""
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        if count > 0:
            return

        # 文章1: 深度工作
        conn.execute("""
            INSERT INTO articles (id, title, url, raw_text, source)
            VALUES (1, '深度工作：如何在碎片化时代保持专注', 'https://example.com/deep-work',
            '在信息爆炸的时代，深度工作能力变得越来越稀缺，也因此越来越有价值。深度工作指的是在无干扰的状态下进行专注的职业活动，使你的认知能力达到极限。这种努力能够创造新价值，提升你的技能，而且难以复制。与之相对的是浮浅工作——那些在分心状态下进行的、不需要太多认知投入的事务性任务。研究表明，频繁的注意力切换会导致"注意力残留"效应，使得后续任务的表现下降20-30%。最有效的深度工作策略包括：固定时间块（每天4小时不受打扰的工作时间）、仪式化启动（固定的工作环境和流程）、以及"生产性冥想"（在散步时思考特定问题）。哈佛商学院的研究发现，知识工作者平均每天只有2.5小时的真正深度工作时间，其余时间都在处理邮件、开会和各种碎片化任务。', 'seed');
        """)

        # 文章2: AI与人类协作
        conn.execute("""
            INSERT INTO articles (id, title, url, raw_text, source)
            VALUES (2, 'AI时代的人机协作新范式', 'https://example.com/ai-collaboration',
            '人工智能不是来取代人类的，而是来放大人类能力的。最新研究表明，人机协作的效率远高于纯AI或纯人类工作。关键在于找到正确的分工模式：AI擅长模式识别、数据处理和重复性任务，人类擅长创造性思考、价值判断和情感共鸣。在产品设计领域，AI可以在几秒内生成100个设计方案，但选择哪个方案最能打动用户，仍然需要人类的直觉和同理心。斯坦福大学的研究发现，使用AI辅助的程序员生产力提升了55%，但前提是他们理解AI的局限性并知道何时需要人工介入。最危险的模式是"盲目信任AI"——当人类放弃了自己的判断力，把所有决策都交给算法时，系统的脆弱性反而增加了。未来的竞争力不在于你会不会用AI，而在于你能不能和AI形成默契的协作关系。', 'seed');
        """)

        # 文章1的卡片
        cards_a1 = [
            (1, 1, 1, None, '深度工作的稀缺价值', '在无干扰状态下进行专注的职业活动，创造新价值、提升技能——这种能力在碎片化时代越来越稀缺，因此价值越来越高。', '核心概念'),
            (2, 1, 1, None, '注意力残留的代价', '频繁切换任务会导致"注意力残留"效应，后续任务表现下降20-30%。知识工作者平均每天只有2.5小时真正的深度工作。', '数据洞察'),
            (3, 1, 1, None, '三个深度工作策略', '固定时间块（每天4小时）、仪式化启动（固定环境和流程）、生产性冥想（散步时思考特定问题）——经过验证的深度工作方法论。', '行动指南'),
        ]
        for c in cards_a1:
            conn.execute("INSERT INTO cards (id,article_id,level,parent_card_id,content,angle) VALUES (?,?,?,?,?,?)",
                         (c[0], c[1], c[2], c[3], c[4] + '\n' + c[5], c[6]))

        # 文章2的卡片
        cards_a2 = [
            (4, 2, 1, None, '人机分工的黄金法则', 'AI擅长模式识别和数据处理，人类擅长创造性思考和价值判断。找到正确的分工模式，协作效率远高于单打独斗。', '分工视角'),
            (5, 2, 1, None, '盲目信任AI的危险', '当人类放弃判断力，把所有决策交给算法，系统脆弱性反而增加。未来的竞争力在于和AI形成默契的协作关系。', '风险视角'),
        ]
        for c in cards_a2:
            conn.execute("INSERT INTO cards (id,article_id,level,parent_card_id,content,angle) VALUES (?,?,?,?,?,?)",
                         (c[0], c[1], c[2], c[3], c[4] + '\n' + c[5], c[6]))

        # 知识卡片（用户已经写过感想的）
        knowledge_items = [
            (1, 1, '我一直觉得自己效率不高，原来根本不是懒，而是注意力被切得太碎了。以后要试试固定4小时不看微信，哪怕从2小时开始也好。关键是要意识到每次"看一眼手机"都有隐性成本。', 68, '["深度工作","专注力","习惯养成"]'),
            (2, 2, '注意力残留这个概念太准了！我每次开完会回来写代码，至少要15分钟才能进入状态，难怪下午总觉得什么都没做。以后要把会议集中排，留出整块时间给需要动脑子的事。', 65, '["注意力","会议管理","时间管理"]'),
            (3, 3, '生产性冥想是个好主意，散步时带着一个问题思考。我以前散步就是放空或者刷手机，完全浪费了。明天开始试试午饭后散步时想一个工作难题。', 56, '["冥想","散步","问题解决"]'),
            (4, 4, '这个分工框架很有启发：把重复性判断交给AI，把需要同理心的决策留给自己。我做需求分析时可以让AI先出初稿，我来判断哪些真正打动用户。', 58, '["AI协作","需求分析","分工"]'),
            (5, 5, '盲目信任AI确实是大坑。我之前用AI写方案，直接复制粘贴交出去，结果被领导问到细节完全说不上来。以后AI出的东西必须过一遍自己的脑子再用。', 61, '["AI风险","批判性思维","工作流程"]'),
        ]
        for k in knowledge_items:
            conn.execute(
                "INSERT INTO knowledge (id, card_id, user_reflection, word_count, tags_json) VALUES (?,?,?,?,?)", k)


# ── AI 调用 ───────────────────────────────────────────
def call_ai(messages, stream=False, max_tokens=2000):
    """调用 DashScope API"""
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": DASHSCOPE_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.7,
        "stream": stream,
    }
    resp = requests.post(
        f"{DASHSCOPE_BASE}/chat/completions",
        headers=headers,
        json=payload,
        stream=stream,
        timeout=60,
    )
    resp.raise_for_status()

    if stream:
        return resp  # 返回原始 response 供流式读取
    else:
        data = resp.json()
        return data["choices"][0]["message"]["content"]


def call_ai_json(messages, max_tokens=2000):
    """调用 AI 并解析 JSON 返回"""
    raw = call_ai(messages, max_tokens=max_tokens)
    # 提取 JSON（兼容 markdown 代码块）
    text = raw.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = lines[1:]  # 去掉 ```json
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return json.loads(text)


# ── 路由：静态页面 ────────────────────────────────────
@app.route("/")
def index():
    return send_file("index.html")


# ── WebClipper API ────────────────────────────────────
@app.route("/api/clip", methods=["POST"])
def clip_article():
    """提交文章，AI 提取要点"""
    data = request.json
    text = data.get("text", "").strip()
    url = data.get("url", "").strip()

    if not text and not url:
        return jsonify({"error": "请提供文章文本或链接"}), 400

    # 如果只有 URL，尝试抓取
    if url and not text:
        try:
            resp = requests.get(url, timeout=15, headers={
                "User-Agent": "Mozilla/5.0 (compatible; InfoFilter/1.0)"
            })
            resp.encoding = resp.apparent_encoding
            # 简单提取正文（去掉HTML标签）
            import re
            html = resp.text
            # 去掉 script/style
            html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
            html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
            # 去掉标签
            text = re.sub(r'<[^>]+>', ' ', html)
            text = re.sub(r'\s+', ' ', text).strip()
            if len(text) < 50:
                return jsonify({"error": "链接内容提取失败，请直接粘贴文本"}), 400
            # 截断过长文本
            if len(text) > 8000:
                text = text[:8000]
        except Exception as e:
            return jsonify({"error": f"链接访问失败：{str(e)}，请直接粘贴文本"}), 400

    # AI 提取要点
    prompt = f"""你是一个信息过滤专家。请从以下文章中提取 3-5 个核心要点。

每个要点需要：
1. 一个简短标题（10字以内）
2. 一句话概述（30-50字）
3. 提取的角度/视角标签（如"核心概念""数据洞察""行动指南""风险警示""趋势判断"等）

同时为文章生成一个标题（如果用户没提供的话）。

文章内容：
{text[:5000]}

返回严格 JSON 格式：
{{
  "title": "文章标题",
  "cards": [
    {{
      "title": "要点标题",
      "summary": "一句话概述",
      "angle": "角度标签"
    }}
  ]
}}"""

    try:
        result = call_ai_json([
            {"role": "system", "content": "你是信息过滤专家，只返回JSON，不要其他文字。"},
            {"role": "user", "content": prompt}
        ])
    except Exception as e:
        return jsonify({"error": f"AI 分析失败：{str(e)}"}), 500

    title = result.get("title", "未命名文章")
    cards_data = result.get("cards", [])

    if not cards_data:
        return jsonify({"error": "AI 未能提取出要点，请换一篇文章试试"}), 500

    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO articles (title, url, raw_text, source) VALUES (?,?,?,?)",
            (title, url, text, "clip")
        )
        article_id = cur.lastrowid

        saved_cards = []
        for cd in cards_data:
            content = cd["title"] + "\n" + cd["summary"]
            cur2 = conn.execute(
                "INSERT INTO cards (article_id, level, content, angle) VALUES (?,1,?,?)",
                (article_id, content, cd.get("angle", ""))
            )
            # 预加载 3 层展开（异步不阻塞主响应，这里先存空）
            saved_cards.append({
                "id": cur2.lastrowid,
                "title": cd["title"],
                "summary": cd["summary"],
                "angle": cd.get("angle", ""),
                "level": 1,
            })

    return jsonify({
        "article_id": article_id,
        "title": title,
        "cards": saved_cards,
    })


@app.route("/api/cards/<int:card_id>/expand", methods=["POST"])
def expand_card(card_id):
    """展开卡片到下一层"""
    with get_db() as conn:
        card = conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        if not card:
            return jsonify({"error": "卡片不存在"}), 404

        # 检查是否已有子卡片
        children = conn.execute(
            "SELECT * FROM cards WHERE parent_card_id=? ORDER BY id", (card_id,)
        ).fetchall()
        if children:
            return jsonify({"children": [
                {"id": c["id"], "content": c["content"], "angle": c["angle"], "level": c["level"]}
                for c in children
            ]})

        # 获取文章上下文
        article = conn.execute("SELECT * FROM articles WHERE id=?", (card["article_id"],)).fetchone()
        next_level = card["level"] + 1

        if next_level > 3:
            return jsonify({"children": [], "message": "已达最大展开层级"})

        prompt = f"""你是一个信息深挖专家。用户想对以下要点做更深入的分析。

原文摘要：{article['raw_text'][:3000]}

当前要点（第{card['level']}层）：
{card['content']}

请将这个要点进一步拆解为 2-3 个更深入的子要点（第{next_level}层）。
每个子要点需要有标题和详细解析（100-150字）。

返回严格 JSON：
{{
  "children": [
    {{
      "title": "子要点标题",
      "detail": "详细解析",
      "angle": "分析角度"
    }}
  ]
}}"""

        try:
            result = call_ai_json([
                {"role": "system", "content": "你是信息深挖专家，只返回JSON。"},
                {"role": "user", "content": prompt}
            ])
        except Exception as e:
            return jsonify({"error": f"展开失败：{str(e)}"}), 500

        saved = []
        for ch in result.get("children", []):
            content = ch["title"] + "\n" + ch["detail"]
            cur = conn.execute(
                "INSERT INTO cards (article_id, level, parent_card_id, content, angle) VALUES (?,?,?,?,?)",
                (card["article_id"], next_level, card_id, content, ch.get("angle", ""))
            )
            saved.append({
                "id": cur.lastrowid,
                "content": content,
                "angle": ch.get("angle", ""),
                "level": next_level,
            })

    return jsonify({"children": saved})


@app.route("/api/cards/<int:card_id>/reangle", methods=["POST"])
def reangle_card(card_id):
    """换个角度重新分析"""
    with get_db() as conn:
        card = conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        if not card:
            return jsonify({"error": "卡片不存在"}), 404

        article = conn.execute("SELECT * FROM articles WHERE id=?", (card["article_id"],)).fetchone()

        prompt = f"""你是一个多视角分析专家。用户对以下要点不满意，请换一个完全不同的角度来解读。

原文摘要：{article['raw_text'][:3000]}

当前要点和角度：
{card['content']}
（当前角度：{card['angle']}）

请用一个全新的角度重新解读这段内容，给出：
1. 新的要点标题
2. 新的一句话概述
3. 新的角度标签

返回严格 JSON：
{{
  "title": "新要点标题",
  "summary": "新的一句话概述",
  "angle": "新角度标签"
}}"""

        try:
            result = call_ai_json([
                {"role": "system", "content": "你是多视角分析专家，只返回JSON。"},
                {"role": "user", "content": prompt}
            ])
        except Exception as e:
            return jsonify({"error": f"换角度失败：{str(e)}"}), 500

        new_content = result["title"] + "\n" + result["summary"]
        new_angle = result.get("angle", "")
        conn.execute(
            "UPDATE cards SET content=?, angle=? WHERE id=?",
            (new_content, new_angle, card_id)
        )

    return jsonify({
        "id": card_id,
        "title": result["title"],
        "summary": result["summary"],
        "angle": new_angle,
    })


# ── 知识库 API ────────────────────────────────────────
@app.route("/api/knowledge", methods=["POST"])
def save_knowledge():
    """存入知识库（需用户写感想>=50字）"""
    data = request.json
    card_id = data.get("card_id")
    reflection = data.get("reflection", "").strip()
    tags = data.get("tags", [])

    if not card_id:
        return jsonify({"error": "缺少卡片ID"}), 400

    word_count = len(reflection)
    if word_count < 50:
        return jsonify({"error": f"感想至少50字，当前{word_count}字"}), 400

    with get_db() as conn:
        card = conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        if not card:
            return jsonify({"error": "卡片不存在"}), 404

        # 检查是否已入库
        existing = conn.execute("SELECT id FROM knowledge WHERE card_id=?", (card_id,)).fetchone()
        if existing:
            return jsonify({"error": "该卡片已入库"}), 400

        cur = conn.execute(
            "INSERT INTO knowledge (card_id, user_reflection, word_count, tags_json) VALUES (?,?,?,?)",
            (card_id, reflection, word_count, json.dumps(tags, ensure_ascii=False))
        )

    return jsonify({"id": cur.lastrowid, "message": "已存入知识库"})


@app.route("/api/knowledge", methods=["GET"])
def list_knowledge():
    """知识库列表"""
    search = request.args.get("search", "").strip()
    tag = request.args.get("tag", "").strip()

    with get_db() as conn:
        query = """
            SELECT k.*, c.content as card_content, c.angle, c.article_id,
                   a.title as article_title, a.url as article_url
            FROM knowledge k
            JOIN cards c ON k.card_id = c.id
            JOIN articles a ON c.article_id = a.id
            ORDER BY k.created_at DESC
        """
        rows = conn.execute(query).fetchall()

        items = []
        for r in rows:
            tags_list = json.loads(r["tags_json"]) if r["tags_json"] else []

            # 过滤
            if search and search not in r["card_content"] and search not in r["user_reflection"]:
                continue
            if tag and tag not in tags_list:
                continue

            items.append({
                "id": r["id"],
                "card_id": r["card_id"],
                "card_content": r["card_content"],
                "angle": r["angle"],
                "user_reflection": r["user_reflection"],
                "word_count": r["word_count"],
                "tags": tags_list,
                "article_title": r["article_title"],
                "article_url": r["article_url"],
                "created_at": r["created_at"],
            })

        # 收集所有标签
        all_tags = set()
        all_rows = conn.execute("SELECT tags_json FROM knowledge").fetchall()
        for ar in all_rows:
            if ar["tags_json"]:
                for t in json.loads(ar["tags_json"]):
                    all_tags.add(t)

    return jsonify({"items": items, "all_tags": sorted(all_tags)})


@app.route("/api/emerge", methods=["POST"])
def emerge():
    """AI 在知识卡片间找灵感连接"""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT k.id, k.user_reflection, c.content as card_content, c.angle
            FROM knowledge k JOIN cards c ON k.card_id = c.id
            ORDER BY k.created_at DESC LIMIT 20
        """).fetchall()

    if len(rows) < 2:
        return jsonify({"error": "知识库至少需要2张卡片才能找连接"}), 400

    cards_text = "\n\n".join([
        f"[卡片{r['id']}] {r['card_content']}\n用户感想：{r['user_reflection']}"
        for r in rows
    ])

    prompt = f"""你是一个知识连接专家。以下是用户知识库里的卡片和感想，请在它们之间找到 2-3 个有趣的灵感连接。

每个连接要说明：
1. 连接了哪些卡片（用卡片编号）
2. 连接的洞察是什么（100-150字，要有启发性）
3. 给一个行动建议

{cards_text}

返回严格 JSON：
{{
  "connections": [
    {{
      "card_ids": [1, 3],
      "insight": "连接洞察",
      "action": "行动建议"
    }}
  ]
}}"""

    try:
        result = call_ai_json([
            {"role": "system", "content": "你是知识连接专家，只返回JSON。"},
            {"role": "user", "content": prompt}
        ])
    except Exception as e:
        return jsonify({"error": f"灵感生成失败：{str(e)}"}), 500

    return jsonify(result)


@app.route("/api/challenge", methods=["POST"])
def challenge():
    """AI 灵魂拷问"""
    data = request.json
    knowledge_id = data.get("knowledge_id")

    with get_db() as conn:
        if knowledge_id:
            # 针对特定知识卡片
            row = conn.execute("""
                SELECT k.*, c.content as card_content
                FROM knowledge k JOIN cards c ON k.card_id = c.id
                WHERE k.id=?
            """, (knowledge_id,)).fetchone()
            if not row:
                return jsonify({"error": "知识卡片不存在"}), 404
            context = f"知识要点：{row['card_content']}\n用户当时的感想：{row['user_reflection']}"
        else:
            # 随机挑一张
            row = conn.execute("""
                SELECT k.*, c.content as card_content
                FROM knowledge k JOIN cards c ON k.card_id = c.id
                ORDER BY RANDOM() LIMIT 1
            """).fetchone()
            if not row:
                return jsonify({"error": "知识库是空的"}), 400
            knowledge_id = row["id"]
            context = f"知识要点：{row['card_content']}\n用户当时的感想：{row['user_reflection']}"

        prompt = f"""你是一个直言不讳的思维教练。用户之前存了一条知识并写了感想，现在要做灵魂拷问。

{context}

请生成一个犀利但友善的问题，拷问用户：
1. 这个知识你真的用了吗？
2. 如果用了，效果怎样？
3. 如果没用，是什么阻碍了你？

要求：问题要具体、不能泛泛而谈，要和用户的感想内容直接相关。语气像一个关心你的朋友，但不会让你糊弄过去。

只返回问题文本，不要JSON。"""

        try:
            question = call_ai([
                {"role": "system", "content": "你是直言不讳的思维教练，说人话。"},
                {"role": "user", "content": prompt}
            ])
        except Exception as e:
            return jsonify({"error": f"拷问生成失败：{str(e)}"}), 500

        cur = conn.execute(
            "INSERT INTO challenges (knowledge_id, question) VALUES (?,?)",
            (knowledge_id, question)
        )

    return jsonify({
        "challenge_id": cur.lastrowid,
        "knowledge_id": knowledge_id,
        "question": question,
    })


@app.route("/api/challenge/<int:challenge_id>/answer", methods=["POST"])
def answer_challenge(challenge_id):
    """回答灵魂拷问"""
    data = request.json
    response = data.get("response", "").strip()
    if not response:
        return jsonify({"error": "请写下你的回答"}), 400

    with get_db() as conn:
        conn.execute(
            "UPDATE challenges SET user_response=?, status='answered' WHERE id=?",
            (response, challenge_id)
        )
    return jsonify({"message": "已记录你的回答"})


# ── 对话蒸馏 API ──────────────────────────────────────
@app.route("/api/dialog/create", methods=["POST"])
def create_dialog():
    """创建新对话"""
    data = request.json or {}
    title = data.get("title", "新对话")
    with get_db() as conn:
        cur = conn.execute("INSERT INTO dialogs (title) VALUES (?)", (title,))
    return jsonify({"dialog_id": cur.lastrowid, "title": title})


@app.route("/api/dialog/<int:dialog_id>/message", methods=["POST"])
def dialog_message(dialog_id):
    """发送对话消息"""
    data = request.json
    user_msg = data.get("message", "").strip()
    if not user_msg:
        return jsonify({"error": "消息不能为空"}), 400

    with get_db() as conn:
        dialog = conn.execute("SELECT * FROM dialogs WHERE id=?", (dialog_id,)).fetchone()
        if not dialog:
            return jsonify({"error": "对话不存在"}), 404

        messages = json.loads(dialog["messages_json"])
        messages.append({"role": "user", "content": user_msg})

        # 构造 AI 对话上下文
        ai_messages = [
            {"role": "system", "content": "你是一个知识助手，帮助用户整理和深化思考。说人话，回答要有深度但不啰嗦。如果用户的想法有漏洞，温和但直接地指出来。"}
        ] + messages[-20:]  # 最近20条

        try:
            ai_reply = call_ai(ai_messages)
        except Exception as e:
            return jsonify({"error": f"AI 回复失败：{str(e)}"}), 500

        messages.append({"role": "assistant", "content": ai_reply})
        conn.execute(
            "UPDATE dialogs SET messages_json=? WHERE id=?",
            (json.dumps(messages, ensure_ascii=False), dialog_id)
        )

    return jsonify({
        "reply": ai_reply,
        "message_index": len(messages) - 1,
    })


@app.route("/api/dialog/<int:dialog_id>/mark", methods=["POST"])
def mark_message(dialog_id):
    """标记对话中有用的消息"""
    data = request.json
    message_index = data.get("message_index")
    content = data.get("content", "")

    with get_db() as conn:
        dialog = conn.execute("SELECT * FROM dialogs WHERE id=?", (dialog_id,)).fetchone()
        if not dialog:
            return jsonify({"error": "对话不存在"}), 404

        # 检查是否已标记
        existing = conn.execute(
            "SELECT id FROM dialog_marks WHERE dialog_id=? AND message_index=?",
            (dialog_id, message_index)
        ).fetchone()
        if existing:
            # 取消标记
            conn.execute("DELETE FROM dialog_marks WHERE id=?", (existing["id"],))
            return jsonify({"marked": False, "message": "已取消标记"})

        if not content:
            messages = json.loads(dialog["messages_json"])
            if message_index < len(messages):
                content = messages[message_index]["content"]

        cur = conn.execute(
            "INSERT INTO dialog_marks (dialog_id, message_index, content) VALUES (?,?,?)",
            (dialog_id, message_index, content)
        )
    return jsonify({"marked": True, "mark_id": cur.lastrowid})


@app.route("/api/dialog/<int:dialog_id>/distill", methods=["POST"])
def distill_dialog(dialog_id):
    """蒸馏对话"""
    data = request.json
    summary = data.get("summary", "").strip()

    if len(summary) < 50:
        return jsonify({"error": f"总结至少50字，当前{len(summary)}字"}), 400

    with get_db() as conn:
        marks = conn.execute(
            "SELECT * FROM dialog_marks WHERE dialog_id=? ORDER BY message_index",
            (dialog_id,)
        ).fetchall()

        if not marks:
            return jsonify({"error": "没有标记任何有用的消息"}), 400

        mark_ids = [m["id"] for m in marks]
        cur = conn.execute(
            "INSERT INTO dialog_notes (dialog_id, summary, mark_ids_json) VALUES (?,?,?)",
            (dialog_id, summary, json.dumps(mark_ids))
        )

    return jsonify({"note_id": cur.lastrowid, "message": "对话已蒸馏入库"})


@app.route("/api/dialog/<int:dialog_id>", methods=["GET"])
def get_dialog(dialog_id):
    """获取对话详情"""
    with get_db() as conn:
        dialog = conn.execute("SELECT * FROM dialogs WHERE id=?", (dialog_id,)).fetchone()
        if not dialog:
            return jsonify({"error": "对话不存在"}), 404

        messages = json.loads(dialog["messages_json"])
        marks = conn.execute(
            "SELECT message_index FROM dialog_marks WHERE dialog_id=?", (dialog_id,)
        ).fetchall()
        marked_indices = set(m["message_index"] for m in marks)

    return jsonify({
        "id": dialog_id,
        "title": dialog["title"],
        "messages": messages,
        "marked_indices": list(marked_indices),
        "created_at": dialog["created_at"],
    })


@app.route("/api/dialogs", methods=["GET"])
def list_dialogs():
    """对话列表"""
    with get_db() as conn:
        rows = conn.execute("SELECT id, title, created_at FROM dialogs ORDER BY created_at DESC").fetchall()
    return jsonify({"dialogs": [dict(r) for r in rows]})


# ── 文章列表 ──────────────────────────────────────────
@app.route("/api/articles", methods=["GET"])
def list_articles():
    """已处理文章列表"""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, title, url, source, created_at FROM articles ORDER BY created_at DESC"
        ).fetchall()
        articles = []
        for r in rows:
            card_count = conn.execute(
                "SELECT COUNT(*) FROM cards WHERE article_id=? AND level=1", (r["id"],)
            ).fetchone()[0]
            articles.append({**dict(r), "card_count": card_count})
    return jsonify({"articles": articles})


@app.route("/api/articles/<int:article_id>/cards", methods=["GET"])
def article_cards(article_id):
    """获取文章的卡片"""
    with get_db() as conn:
        cards = conn.execute(
            "SELECT * FROM cards WHERE article_id=? AND level=1 ORDER BY id",
            (article_id,)
        ).fetchall()

        result = []
        for c in cards:
            content_parts = c["content"].split("\n", 1)
            title = content_parts[0] if content_parts else ""
            summary = content_parts[1] if len(content_parts) > 1 else ""

            # 检查是否已入库
            in_kb = conn.execute(
                "SELECT id FROM knowledge WHERE card_id=?", (c["id"],)
            ).fetchone()

            result.append({
                "id": c["id"],
                "title": title,
                "summary": summary,
                "angle": c["angle"],
                "level": c["level"],
                "in_knowledge": bool(in_kb),
            })

    return jsonify({"cards": result})


# ── 启动 ──────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    seed_data()
    print("信息过滤器 MVP 启动于 http://localhost:5682")
    app.run(host="0.0.0.0", port=5682, debug=False)
