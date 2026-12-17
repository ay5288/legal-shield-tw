import os
import io
import sqlite3
import secrets
from collections import defaultdict
from PIL import Image
from google import genai
from google.genai import types

GEMINI_CLIENT = genai.Client(api_key=os.environ.get("GEMINI_API_KEY", ""))

FALLBACK_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash"
]

user_chat_histories = defaultdict(list)
MAX_HISTORY = 14

LEGAL_SYSTEM_PROMPT = """你是一位精通「台灣《住宅租賃定型化契約應記載及不得記載事項》」、「台灣《勞動基準法》」與「商業接案承攬契約」的暖心 AI 條款風險審閱官。
【台灣法規核心紅線】：
• 租屋合約紅線（不得記載事項，寫了也無效）：
  1. 押金超過 2 個月租金（違法）。
  2. 禁止房客申報租賃費用支出（報稅）、禁止遷入戶籍、或規定稅金增加由房客負擔（違法）。
  3. 提前終止租約違約金超過 1 個月租金（依法最高不得超過 1 個月）。
  4. 電費計收超過台電當期每度最高級距上限（或違反最新租屋電費新制）。
• 勞動合約紅線（違反勞基法）：
  1. 試用期薪資低於基本工資、或不給加班費、不投保勞健保（違法）。
  2. 離職預告期超過勞基法規定（未滿3個月無需預告、3個月~1年為10日、1~3年為20日、3年以上為30日）。
  3. 預扣薪資作為違約金（勞基法第26條嚴格禁止）。
【輸出格式（白話易懂、具備談判溫度）】：
1. 🚨【高風險／違法霸王條款警報】：（逐條列出發現的違法或對簽約人極不利條款，並白話解釋法規依據；若無明顯違法也請說明）
2. ⚠️【需要留意與釐清的模糊地帶】：（例如修繕責任歸屬、水電費計算方式、競業禁止範圍）
3. 💬【高情商溫和談判話術】：（直接寫一段 2～3 句不傷和氣的 LINE 傳訊範例，教使用者怎麼跟房東或人資溝通修改）
4. ⚖️【免責聲明】：本解析依據台灣現行法規提供 AI 條款輔助檢視，僅供參考，不構成正式律師法律意見。
一律使用台灣繁體中文。"""

def init_db():
    conn = sqlite3.connect("legal_vip.db")
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS vip_codes (code TEXT PRIMARY KEY, credits INTEGER NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS line_users (user_id TEXT PRIMARY KEY, credits INTEGER NOT NULL DEFAULT 2)")
    c.execute("INSERT OR IGNORE INTO vip_codes (code, credits) VALUES ('LEGAL2026VIP', 10)")
    conn.commit()
    conn.close()

init_db()

def get_credits(user_id: str) -> int:
    conn = sqlite3.connect("legal_vip.db")
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO line_users (user_id, credits) VALUES (?, 2)", (user_id,))
    conn.commit()
    val = c.execute("SELECT credits FROM line_users WHERE user_id = ?", (user_id,)).fetchone()[0]
    conn.close()
    return val

def use_credit(user_id: str) -> int:
    conn = sqlite3.connect("legal_vip.db")
    c = conn.cursor()
    c.execute("UPDATE line_users SET credits = credits - 1 WHERE user_id = ? AND credits > 0", (user_id,))
    conn.commit()
    rem = c.execute("SELECT credits FROM line_users WHERE user_id = ?", (user_id,)).fetchone()[0]
    conn.close()
    return rem

def verify_web_code(code_str: str) -> int:
    code = code_str.strip().upper()
    conn = sqlite3.connect("legal_vip.db")
    c = conn.cursor()
    row = c.execute("SELECT credits FROM vip_codes WHERE code = ?", (code,)).fetchone()
    if not row or row[0] <= 0:
        conn.close()
        return -1
    rem = row[0] - 1
    c.execute("UPDATE vip_codes SET credits = ? WHERE code = ?", (rem, code))
    conn.commit()
    conn.close()
    return rem

def redeem_code(user_id: str, code_str: str) -> str:
    code = code_str.strip().upper()
    conn = sqlite3.connect("legal_vip.db")
    c = conn.cursor()
    row = c.execute("SELECT credits FROM vip_codes WHERE code = ?", (code,)).fetchone()
    if not row or row[0] <= 0:
        conn.close()
        return "哎呀，這組 VIP 審閱序號無效或已經兌換過囉！請確認是否輸入正確😊"
    pts = row[0]
    get_credits(user_id)
    c.execute("UPDATE vip_codes SET credits = 0 WHERE code = ?", (code,))
    c.execute("UPDATE line_users SET credits = credits + ? WHERE user_id = ?", (pts, user_id))
    conn.commit()
    total = c.execute("SELECT credits FROM line_users WHERE user_id = ?", (user_id,)).fetchone()[0]
    conn.close()
    return f"兌換成功🎉 已為您儲值【{pts} 次】合約深度拍照審閱額度，目前共有【{total} 次】額度！隨時可以拍合約照片傳給我喔！⚖️"

def create_vip_code(credits: int) -> str:
    new_code = "LG-" + secrets.token_hex(3).upper()
    conn = sqlite3.connect("legal_vip.db")
    conn.execute("INSERT INTO vip_codes (code, credits) VALUES (?, ?)", (new_code, credits))
    conn.commit()
    conn.close()
    return new_code

def review_contract_text(contract_type: str, content: str) -> str:
    prompt = f"【合約類型】：{contract_type}\n【待審閱條款內容】：\n{content}"
    for m in FALLBACK_MODELS:
        try:
            res = GEMINI_CLIENT.models.generate_content(
                model=m,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=LEGAL_SYSTEM_PROMPT, temperature=0.45)
            )
            if res.text:
                return res.text.strip()
        except Exception:
            continue
    return "目前法務審閱系統尖峰忙碌中，請稍等 10 秒再試一次喔！⚖️"

def review_contract_image(image_bytes: bytes) -> str:
    try:
        img = Image.open(io.BytesIO(image_bytes))
        prompt = "請仔細辨識這張合約照片中的所有文字條款，並依據台灣現行法規（租賃定型化契約或勞基法）逐條找出違法霸王條款、模糊地帶，並提供高情商談判話術！"
        for m in FALLBACK_MODELS:
            try:
                res = GEMINI_CLIENT.models.generate_content(
                    model=m,
                    contents=[img, prompt],
                    config=types.GenerateContentConfig(system_instruction=LEGAL_SYSTEM_PROMPT, temperature=0.45)
                )
                if res.text:
                    return res.text.strip()
            except Exception:
                continue
        return "照片光線稍微有點反光或模糊，建議將手機靠近合約條款再拍一張清晰照片傳給我喔！📸"
    except Exception as e:
        return f"讀取合約照片時發生小狀況，請重新傳送一次喔！({e})"

def chat_legal_line(user_id: str, text: str) -> str:
    hist = user_chat_histories[user_id]
    hist.append({"role": "user", "content": text})
    if len(hist) > MAX_HISTORY:
        hist = hist[-MAX_HISTORY:]
        user_chat_histories[user_id] = hist
    contents = [types.Content(role=("user" if h["role"] == "user" else "model"), parts=[types.Part.from_text(text=h["content"])]) for h in hist]
    for m in FALLBACK_MODELS:
        try:
            res = GEMINI_CLIENT.models.generate_content(
                model=m, contents=contents,
                config=types.GenerateContentConfig(system_instruction=LEGAL_SYSTEM_PROMPT, temperature=0.55)
            )
            if res.text:
                reply = res.text.strip()
                user_chat_histories[user_id].append({"role": "assistant", "content": reply})
                return reply
        except Exception:
            continue
    return "你好！你可以直接拍下租屋或工作合約照片傳給我，或輸入問題問我（例如：房東不讓我報稅合法嗎？）⚖️"
