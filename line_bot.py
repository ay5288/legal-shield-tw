import os
import uuid
import asyncio
import concurrent.futures
import edge_tts
from mutagen.mp3 import MP3
from linebot.v3 import WebhookHandler
from linebot.v3.messaging import (
    Configuration, ApiClient, MessagingApi, MessagingApiBlob,
    ReplyMessageRequest, TextMessage, AudioMessage,
    ShowLoadingAnimationRequest, QuickReply, QuickReplyItem, MessageAction, CameraAction, CameraRollAction, URIAction
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent, ImageMessageContent
import legal_core as core

LINE_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", "")

configuration = Configuration(access_token=LINE_TOKEN)
handler = WebhookHandler(LINE_SECRET)

def make_voice_bubble(text: str):
    if not PUBLIC_URL: return None
    try:
        clean = "".join(c for c in text if c.isalnum() or c in "，。！？、：；「」() \n")
        if not clean.strip(): return None
        fname = f"voice_{uuid.uuid4().hex[:8]}.mp3"
        async def _gen():
            comm = edge_tts.Communicate(clean, "zh-TW-HsiaoChenNeural", rate="+5%")
            await comm.save(fname)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            ex.submit(asyncio.run, _gen()).result()
        dur_ms = int(MP3(fname).info.length * 1000)
        return AudioMessage(original_content_url=f"{PUBLIC_URL}/static/{fname}", duration=dur_ms)
    except Exception:
        return None

def build_quick_reply():
    items = [
        QuickReplyItem(action=CameraAction(label="📸 拍合約抓霸王條款")),
        QuickReplyItem(action=CameraRollAction(label="🖼️ 傳合約截圖")),
        QuickReplyItem(action=MessageAction(label="🏠 租屋常見違法紅線", text="請問台灣租屋合約最常見的5種違法霸王條款有哪些？")),
        QuickReplyItem(action=MessageAction(label="💼 試用期與資遣權益", text="請問公司試用期不給加班費或隨意資遣合法嗎？")),
        QuickReplyItem(action=MessageAction(label="🎫 查詢審閱額度", text="查詢額度"))
    ]
    if PUBLIC_URL:
        items.append(QuickReplyItem(action=URIAction(label="💻 開啟網頁版審閱台", uri=f"{PUBLIC_URL}/legal")))
    return QuickReply(items=items)

def split_bubbles(text: str) -> list:
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(paras) <= 1 or len(text) < 200:
        return [TextMessage(text=text)]
    mid = len(paras) // 2
    return [TextMessage(text="\n\n".join(paras[:mid])), TextMessage(text="\n\n".join(paras[mid:]))]

@handler.add(MessageEvent, message=ImageMessageContent)
def handle_image(event):
    uid = event.source.user_id
    with ApiClient(configuration) as api_client:
        line_api = MessagingApi(api_client)
        blob_api = MessagingApiBlob(api_client)
        try: line_api.show_loading_animation(ShowLoadingAnimationRequest(chatId=uid, loadingSeconds=15))
        except Exception: pass

        if core.get_credits(uid) <= 0:
            msgs = [TextMessage(text="您的免費合約拍照審閱額度已用完囉～想解鎖更多次【AI 逐條拍照抓霸王條款＋談判話術】，請輸入「兌換 您的VIP序號」（測試碼：兌換 LEGAL2026VIP）！⚖️")]
        else:
            img_bytes = blob_api.get_message_content(event.message.id)
            ans = core.review_contract_image(img_bytes)
            rem = core.use_credit(uid)
            msgs = split_bubbles(ans + f"\n\n（🎫 本次扣除 1 次 VIP 拍照審閱額度，剩餘 {rem} 次）")
            v_msg = make_voice_bubble(ans)
            if v_msg: msgs.append(v_msg)

        msgs[-1].quick_reply = build_quick_reply()
        line_api.reply_message_with_http_info(ReplyMessageRequest(reply_token=event.reply_token, messages=msgs))

@handler.add(MessageEvent, message=TextMessageContent)
def handle_text(event):
    uid = event.source.user_id
    txt = event.message.text.strip()
    with ApiClient(configuration) as api_client:
        line_api = MessagingApi(api_client)
        try: line_api.show_loading_animation(ShowLoadingAnimationRequest(chatId=uid, loadingSeconds=10))
        except Exception: pass

        if txt in ["清除記憶", "重新開始"]:
            core.user_chat_histories[uid].clear()
            msgs = [TextMessage(text="審閱紀錄已清空！隨時拍下合約條款或直接打字問我法律權益問題喔⚖️")]
        elif txt in ["查詢額度", "點數"]:
            msgs = [TextMessage(text=f"您目前還有【{core.get_credits(uid)} 次】VIP 合約拍照深度審閱額度喔！⚖️")]
        elif txt.startswith("兌換"):
            msgs = [TextMessage(text=core.redeem_code(uid, txt.replace("兌換", "").strip()))]
        else:
            ans = core.chat_legal_line(uid, txt)
            msgs = split_bubbles(ans)
            v_msg = make_voice_bubble(ans)
            if v_msg: msgs.append(v_msg)

        msgs[-1].quick_reply = build_quick_reply()
        line_api.reply_message_with_http_info(ReplyMessageRequest(reply_token=event.reply_token, messages=msgs))
