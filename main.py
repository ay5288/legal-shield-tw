import os
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from linebot.v3.exceptions import InvalidSignatureError
import legal_core as core
from line_bot import handler

app = FastAPI()
app.mount("/static", StaticFiles(directory="."), name="static")

ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "LEGAL8888")

class LegalWebReq(BaseModel):
    contract_type: str
    content: str
    vip_code: str = ""

@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/legal", methods=["GET", "HEAD"])
async def page_legal():
    return FileResponse("legal.html")

@app.post("/api/review")
async def api_review(req: LegalWebReq):
    if len(req.content) > 600:
        rem = core.verify_web_code(req.vip_code)
        if rem < 0:
            raise HTTPException(status_code=403, detail="🔒 超過 600 字的完整合約長文審閱需輸入 VIP 兌換碼（測試碼：LEGAL2026VIP）！")
    ans = core.review_contract_text(req.contract_type, req.content)
    return {"reading": ans}

@app.get("/admin/gen_code")
async def admin_gen(secret: str, credits: int = 3):
    if secret != ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="密碼錯誤")
    code = core.create_vip_code(credits)
    return {"vip_code": code, "credits": credits}

@app.post("/callback")
async def callback(request: Request):
    sig = request.headers.get("X-Line-Signature", "")
    body = await request.body()
    try: handler.handle(body.decode("utf-8"), sig)
    except InvalidSignatureError: raise HTTPException(status_code=400, detail="Invalid signature")
    return "OK"

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
