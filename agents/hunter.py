import os
import re
import sys
import json
import time
import random
import smtplib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
from email.header import Header
from email.utils import formataddr
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

try:
    from agents.gemini_client import ask_gemini
except Exception:
    ask_gemini = None

APPS_SCRIPT_URL = os.environ.get("APPS_SCRIPT_URL", "").strip()
BRIDGE_SECRET = os.environ.get("BRIDGE_SECRET", "").strip()
SITE_URL = os.environ.get("SITE_URL", "https://phanquochuy198186-art.github.io/ai-company").strip().rstrip("/")
GMAIL_USER = (os.environ.get("OUTREACH_GMAIL_USER") or os.environ.get("GMAIL_USER") or "").strip()
GMAIL_APP_PASSWORD = re.sub(
    r"\s+", "", os.environ.get("OUTREACH_GMAIL_APP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or ""
)
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()

DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.json"

MAX_NEW_LEADS_PER_RUN = 12
MAX_EMAILS_PER_RUN = 6
MAX_FOLLOWUPS_PER_RUN = 3
FOLLOWUP_AFTER_SECONDS = 72 * 3600

VN_ZONES = [
    ("TP.HCM - Quận 1/3/5", "10.75,106.66,10.80,106.71"),
    ("TP.HCM - Thủ Đức / Bình Thạnh", "10.80,106.70,10.86,106.78"),
    ("TP.HCM - Quận 7 / Tân Bình", "10.72,106.64,10.81,106.73"),
    ("Hà Nội - Hoàn Kiếm / Đống Đa", "21.00,105.81,21.04,105.86"),
    ("Hà Nội - Cầu Giấy / Thanh Xuân", "20.98,105.77,21.04,105.82"),
    ("Đà Nẵng", "16.03,108.19,16.08,108.25"),
    ("Đà Lạt", "11.92,108.42,11.96,108.46"),
    ("Nha Trang", "12.22,109.18,12.26,109.20"),
    ("Cần Thơ", "10.02,105.76,10.05,105.79"),
    ("Hải Phòng", "20.84,106.66,20.87,106.70"),
    ("Huế", "16.45,107.57,16.48,107.61"),
    ("Vũng Tàu", "10.33,107.06,10.37,107.10"),
    ("Biên Hòa", "10.94,106.80,10.97,106.85"),
    ("Thủ Dầu Một (Bình Dương)", "10.96,106.64,11.00,106.68"),
    ("Phan Thiết", "10.91,108.08,10.95,108.12"),
    ("Quy Nhơn", "13.75,109.20,13.79,109.24"),
]

CATEGORY_LABELS = {
    "cafe": "Quán Cà phê / Trà sữa",
    "restaurant": "Nhà hàng / Quán ăn",
    "fast_food": "Quán ăn nhanh",
    "beauty": "Spa / Làm đẹp",
    "hairdresser": "Tiệm Tóc / Barber",
    "bakery": "Tiệm Bánh ngọt",
    "florist": "Shop Hoa tươi",
    "clothes": "Shop Thời trang",
    "mobile_phone": "Shop Phụ kiện / Điện thoại",
    "hotel": "Khách sạn / Homestay",
    "guest_house": "Homestay / Nhà nghỉ",
    "dentist": "Phòng khám / Nha khoa",
    "fitness_centre": "Phòng Gym / Yoga",
}

FORUM_FEEDS = [
    ("Reddit r/forhire", "https://www.reddit.com/r/forhire/new.rss?limit=20", True),
    ("Reddit r/slavelabour", "https://www.reddit.com/r/slavelabour/new.rss?limit=20", True),
    ("Reddit r/freelance_forhire", "https://www.reddit.com/r/freelance_forhire/new.rss?limit=20", True),
    ("Reddit r/DesignJobs", "https://www.reddit.com/r/DesignJobs/new.rss?limit=15", True),
    ("Reddit r/DoneDirtCheap", "https://www.reddit.com/r/DoneDirtCheap/new.rss?limit=15", True),
    ("Reddit r/HireAWriter", "https://www.reddit.com/r/HireAWriter/new.rss?limit=15", True),
    ("WeWorkRemotely Frontend", "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss", False),
    ("WeWorkRemotely Design", "https://weworkremotely.com/categories/remote-design-jobs.rss", False),
]

FORUM_KEYWORDS = (
    "web", "website", "landing", "html", "css", "page", "menu", "portfolio", "frontend",
    "script", "python", "tool", "bot", "automation", "scrape", "sheets", "ui", "ux",
    "writer", "article", "content", "video script", "tiktok", "copy", "doc",
)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


def now_vn() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%H:%M %d/%m/%Y")


def push_log(agent: str, message: str, order_id: str = "HUNTER", level: str = "INFO"):
    print(f"[{level}] {agent}: {message}")
    if not APPS_SCRIPT_URL or not BRIDGE_SECRET:
        return
    try:
        requests.post(
            APPS_SCRIPT_URL,
            json={
                "action": "log",
                "secret": BRIDGE_SECRET,
                "agent": agent,
                "orderId": order_id,
                "message": message,
                "level": level,
            },
            timeout=20,
        )
    except Exception as e:
        print(f"[WARN] Log Apps Script: {e}")


def notify_discord(message: str):
    if not DISCORD_WEBHOOK:
        return
    try:
        requests.post(DISCORD_WEBHOOK, json={"content": message[:1900]}, timeout=15)
    except Exception as e:
        print(f"[WARN] Discord webhook: {e}")


def load_leads() -> list:
    if LEADS_FILE.exists():
        try:
            data = json.loads(LEADS_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def save_leads(leads: list):
    LEADS_FILE.write_text(json.dumps(leads[:250], ensure_ascii=False, indent=2), encoding="utf-8")


def extract_email(raw: str) -> str:
        m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw or "")
