import os
import socket
import time
from typing import Any, Dict, List, Optional
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

APP_KEY = os.getenv("KIWOOM_APP_KEY", "").strip()
SECRET_KEY = os.getenv("KIWOOM_SECRET_KEY", "").strip()
BASE_URL = os.getenv("KIWOOM_BASE_URL", "https://api.kiwoom.com").strip()

app = FastAPI(title="키움증권 REST API 테마·수급 앱 서버")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

token_cache: Dict[str, Any] = {
    "access_token": None,
    "expires_at": 0,
    "last_error": "API 키 미설정 (.env 파일 또는 앱 설정 화면에서 APP_KEY와 SECRET_KEY를 입력하세요)",
}


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


async def get_access_token() -> Optional[str]:
    global APP_KEY, SECRET_KEY, BASE_URL
    load_dotenv(override=True)
    APP_KEY = os.getenv("KIWOOM_APP_KEY", "").strip()
    SECRET_KEY = os.getenv("KIWOOM_SECRET_KEY", "").strip()
    BASE_URL = os.getenv("KIWOOM_BASE_URL", "https://api.kiwoom.com").strip()

    if not APP_KEY or not SECRET_KEY or "여기에" in APP_KEY or "여기에" in SECRET_KEY:
        token_cache["last_error"] = "앱 우측 상단 ⚙️ 설정에서 키움 APP_KEY와 SECRET_KEY를 입력하세요."
        return None

    now = time.time()
    if token_cache["access_token"] and now < token_cache["expires_at"] - 60:
        return token_cache["access_token"]

    url = f"{BASE_URL}/oauth2/token"
    payload = {
        "grant_type": "client_credentials",
        "appkey": APP_KEY,
        "secretkey": SECRET_KEY,
    }
    headers = {"Content-Type": "application/json;charset=UTF-8"}

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(url, json=payload, headers=headers)
            data = res.json()
            if res.status_code == 200 and data.get("token"):
                token_cache["access_token"] = data["token"]
                token_cache["expires_at"] = now + 43200
                token_cache["last_error"] = None
                return data["token"]
            else:
                token_cache["last_error"] = data.get("return_msg", f"토큰 발급 실패 (HTTP {res.status_code})")
                return None
    except Exception as e:
        token_cache["last_error"] = f"키움 API 서버 통신 오류: {str(e)}"
        return None


async def call_kiwoom_tr(endpoint: str, api_id: str, body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    token = await get_access_token()
    if not token:
        return None

    url = f"{BASE_URL}{endpoint}"
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "authorization": f"Bearer {token}",
        "api-id": api_id,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(url, json=body, headers=headers)
            if res.status_code == 200:
                return res.json()
            token_cache["last_error"] = f"TR({api_id}) 호출 오류: HTTP {res.status_code}"
            return None
    except Exception as e:
        token_cache["last_error"] = f"TR({api_id}) 예외: {str(e)}"
        return None


def parse_stock_rows(raw: Optional[Dict], list_key: str, limit: int = 8) -> List[Dict]:
    if not raw or list_key not in raw or not isinstance(raw[list_key], list):
        return []
    parsed = []
    for row in raw[list_key][:limit]:
        parsed.append({
            "code": row.get("stk_cd", ""),
            "name": row.get("stk_nm", "-"),
            "change_rate": float(str(row.get("flu_rt", 0)).replace("+", "") or 0),
            "price": int(abs(float(str(row.get("cur_prc", 0)).replace(",", "") or 0))),
            "amount": int(float(str(row.get("trde_prica", 0)).replace(",", "") or 0)),
            "volume": int(float(str(row.get("trde_qty", 0)).replace(",", "") or 0)),
            "net_qty": int(float(str(row.get("netprps_qty", 0)).replace(",", "") or 0)),
            "net_amt": int(float(str(row.get("netprps_amt", 0)).replace(",", "") or 0)),
        })
    return parsed


@app.post("/api/config")
async def save_api_config(payload: Dict[str, str]):
    """스마트폰이나 PC 앱 화면에서 직접 키움 API 키를 저장할 수 있는 엔드포인트"""
    app_key = payload.get("app_key", "").strip()
    secret_key = payload.get("secret_key", "").strip()
    base_url = payload.get("base_url", "https://api.kiwoom.com").strip()

    with open(".env", "w", encoding="utf-8") as f:
        f.write(f"KIWOOM_APP_KEY={app_key}\n")
        f.write(f"KIWOOM_SECRET_KEY={secret_key}\n")
        f.write(f"KIWOOM_BASE_URL={base_url}\n")

    token_cache["access_token"] = None
    token_cache["expires_at"] = 0
    token = await get_access_token()
    return {
        "connected": bool(token),
        "status_message": "키움 REST API 연결 성공!" if token else token_cache["last_error"],
    }


@app.get("/api/dashboard")
async def get_dashboard_data():
    token = await get_access_token()
    mobile_url = f"http://{get_local_ip()}:8000"

    if not token:
        return {
            "connected": False,
            "status_message": token_cache["last_error"],
            "mobile_url": mobile_url,
            "timestamp": None,
            "sections": {
                "featured_theme": {"title": "주목 테마", "theme_code": "", "theme_name": "", "items": []},
                "surge_amount": {"title": "거래대금 급증", "items": []},
                "surge_volume": {"title": "거래량 급증", "items": []},
                "top_gainers": {"title": "상승률 상위", "items": []},
                "foreign_net_buy": {"title": "외국인 순매수", "items": []},
                "inst_net_buy": {"title": "기관 순매수", "items": []},
            },
            "themes": [],
            "news": [],
        }

    theme_res = await call_kiwoom_tr("/api/dostk/thme", "ka90001", {"qry_tp": "0", "date_tp": "1"})
    amount_res = await call_kiwoom_tr("/api/dostk/rkinfo", "ka10032", {"mrkt_tp": "000"})
    volume_res = await call_kiwoom_tr("/api/dostk/rkinfo", "ka10030", {"mrkt_tp": "000", "sort_tp": "1"})
    gainers_res = await call_kiwoom_tr("/api/dostk/rkinfo", "ka10027", {"mrkt_tp": "000", "sort_tp": "1"})
    foreign_res = await call_kiwoom_tr("/api/dostk/rkinfo", "ka10065", {"mrkt_tp": "000", "trde_tp": "1", "orgn_tp": "9000"})
    inst_res = await call_kiwoom_tr("/api/dostk/rkinfo", "ka10065", {"mrkt_tp": "000", "trde_tp": "1", "orgn_tp": "9999"})

    top_theme_code = ""
    top_theme_name = ""
    theme_items = []
    themes_list = []

    if theme_res and isinstance(theme_res.get("thema_grp"), list):
        for th in theme_res["thema_grp"][:30]:
            themes_list.append({
                "code": th.get("thema_grp_cd", ""),
                "name": th.get("thema_nm", ""),
                "change_rate": float(str(th.get("flu_rt", 0)).replace("+", "") or 0),
            })
        if len(theme_res["thema_grp"]) > 0:
            first_theme = theme_res["thema_grp"][0]
            top_theme_code = first_theme.get("thema_grp_cd", "")
            top_theme_name = first_theme.get("thema_nm", "")
            if top_theme_code:
                th_stocks = await call_kiwoom_tr("/api/dostk/thme", "ka90002", {"thema_grp_cd": top_theme_code})
                theme_items = parse_stock_rows(th_stocks, "thema_comp_stk", limit=8)

    return {
        "connected": True,
        "status_message": "키움 REST API 실시간 연동됨",
        "mobile_url": mobile_url,
        "timestamp": time.strftime("%m월 %d일 %H:%M:%S"),
        "sections": {
            "featured_theme": {
                "title": f"주목 테마{f' · {top_theme_name}' if top_theme_name else ''}",
                "theme_code": top_theme_code,
                "theme_name": top_theme_name,
                "items": theme_items,
            },
            "surge_amount": {
                "title": "거래대금 급증",
                "items": parse_stock_rows(amount_res, "trde_prica_upper", 8),
            },
            "surge_volume": {
                "title": "거래량 급증",
                "items": parse_stock_rows(volume_res, "tdy_trde_qty_upper", 8),
            },
            "top_gainers": {
                "title": "상승률 상위",
                "items": parse_stock_rows(gainers_res, "pred_pre_flu_rt_upper", 8),
            },
            "foreign_net_buy": {
                "title": "외국인 순매수",
                "items": parse_stock_rows(foreign_res, "opmr_invsr_trde_upper", 8),
            },
            "inst_net_buy": {
                "title": "기관 순매수",
                "items": parse_stock_rows(inst_res, "opmr_invsr_trde_upper", 8),
            },
        },
        "themes": themes_list,
        "news": [],
    }


@app.get("/api/theme/{theme_code}")
async def get_theme_detail(
    theme_code: str,
    sort_by: str = Query("change_rate", enum=["change_rate", "amount", "volume"]),
):
    token = await get_access_token()
    if not token:
        return {
            "connected": False,
            "status_message": token_cache["last_error"],
            "theme_code": theme_code,
            "items": [],
        }

    th_stocks = await call_kiwoom_tr("/api/dostk/thme", "ka90002", {"thema_grp_cd": theme_code})
    items = []
    if th_stocks and isinstance(th_stocks.get("thema_comp_stk"), list):
        for row in th_stocks["thema_comp_stk"][:20]:
            items.append({
                "code": row.get("stk_cd", ""),
                "name": row.get("stk_nm", "-"),
                "change_rate": float(str(row.get("flu_rt", 0)).replace("+", "") or 0),
                "price": int(abs(float(str(row.get("cur_prc", 0)).replace(",", "") or 0))),
                "amount": int(float(str(row.get("trde_prica", 0)).replace(",", "") or 0)),
                "volume": int(float(str(row.get("trde_qty", 0)).replace(",", "") or 0)),
            })

    items.sort(key=lambda x: x.get(sort_by, 0), reverse=True)

    return {
        "connected": True,
        "theme_code": theme_code,
        "sort_by": sort_by,
        "items": items[:20],
    }


os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/sw.js")
async def serve_sw():
    return FileResponse("static/sw.js", media_type="application/javascript")


@app.get("/manifest.json")
async def serve_manifest():
    return FileResponse("static/manifest.json", media_type="application/manifest+json")


@app.get("/")
async def serve_index():
    return FileResponse("static/index.html")


if __name__ == "__main__":
    import uvicorn
    ip = get_local_ip()
    print("=" * 60)
    print("  키움증권 REST API 스마트폰 앱(PWA) 서버가 실행되었습니다")
    print(f"  1. PC 접속 주소        : http://localhost:8000")
    print(f"  2. 스마트폰 앱 설치주소: http://{ip}:8000 (동일 Wi-Fi)")
    print("     -> 스마트폰에서 접속 후 [앱 설치] 버튼을 누르면 홈 화면에 설치됩니다.")
    print("=" * 60)
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
