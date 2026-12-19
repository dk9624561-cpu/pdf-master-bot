import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv
from telegram.constants import ParseMode

load_dotenv()

DATA_FILE = Path(__file__).parent / "auth_data.json"


class AuthManager:
    def __init__(self):
        raw_owner = os.getenv("OWNER_ID") or os.getenv("ADMIN_ID") or "8711649755"
        try:
            self.owner_id = int(str(raw_owner).strip())
        except ValueError:
            self.owner_id = 0
        self._data = self._load()

    def _load(self) -> dict:
        if DATA_FILE.exists():
            try:
                return json.loads(DATA_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"users": {}, "authorized": {}, "referrals": {}}

    def _save(self):
        DATA_FILE.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")

    def is_owner(self, user_id: int) -> bool:
        return int(user_id) == self.owner_id

    async def register_user(self, user_id: int, name: str = "", username: str = "N/A", referred_by: int = None):
        uid = str(user_id)
        is_new = uid not in self._data["users"]
        if is_new:
            self._data["users"][uid] = {
                "user_id": int(user_id),
                "name": name or "User",
                "username": username or "N/A",
                "joined_at": datetime.now().isoformat(),
                "wallet": 0,
                "referred_by": referred_by if (referred_by and str(referred_by) != uid) else None,
            }
            if referred_by and str(referred_by) != uid:
                rid = str(referred_by)
                self._data["referrals"].setdefault(rid, [])
                if uid not in self._data["referrals"][rid]:
                    self._data["referrals"][rid].append(uid)
                    if rid in self._data["users"]:
                        self._data["users"][rid]["wallet"] = self._data["users"][rid].get("wallet", 0) + 10
            self._save()
        return is_new

    async def is_authorized(self, user_id: int) -> bool:
        if self.is_owner(user_id):
            return True
        uid = str(user_id)
        entry = self._data["authorized"].get(uid)
        if not entry:
            return False
        expiry = entry.get("expiry_date")
        if expiry:
            try:
                if datetime.fromisoformat(expiry) < datetime.now():
                    del self._data["authorized"][uid]
                    self._save()
                    return False
            except ValueError:
                return False
        return True

    async def add_user(self, user_id: int, name: str = "Unknown", username: str = "N/A", days: int = 0):
        uid = str(user_id)
        expiry_iso = (datetime.now() + timedelta(days=days)).isoformat() if days and days > 0 else None
        self._data["authorized"][uid] = {
            "user_id": int(user_id),
            "name": name,
            "username": username,
            "added_at": datetime.now().isoformat(),
            "expiry_date": expiry_iso,
        }
        if uid not in self._data["users"]:
            self._data["users"][uid] = {
                "user_id": int(user_id),
                "name": name,
                "username": username,
                "joined_at": datetime.now().isoformat(),
                "wallet": 0,
                "referred_by": None,
            }
        self._save()

    async def remove_user(self, user_id: int):
        uid = str(user_id)
        if uid in self._data["authorized"]:
            del self._data["authorized"][uid]
            self._save()

    async def get_user_data(self, user_id: int):
        uid = str(user_id)
        u = self._data["users"].get(uid)
        a = self._data["authorized"].get(uid)
        if not u and not a:
            return None
        merged = dict(u or {})
        if a:
            merged["name"] = merged.get("name") or a.get("name", "User")
            merged["username"] = merged.get("username") or a.get("username", "N/A")
            raw_exp = a.get("expiry_date")
            merged["expiry_date"] = datetime.fromisoformat(raw_exp) if raw_exp else None
        else:
            merged["expiry_date"] = None
        return merged

    async def get_referral_count(self, user_id: int) -> int:
        return len(self._data["referrals"].get(str(user_id), []))

    async def get_wallet(self, user_id: int) -> int:
        u = self._data["users"].get(str(user_id), {})
        return int(u.get("wallet", 0))

    async def get_all_auth_users(self) -> list:
        active = []
        for uid, info in list(self._data["authorized"].items()):
            if await self.is_authorized(int(uid)):
                active.append(info)
        return active

    async def get_all_user_ids(self) -> list:
        ids = {int(k) for k in self._data["users"].keys()}
        ids.update(int(k) for k in self._data["authorized"].keys())
        if self.owner_id:
            ids.add(self.owner_id)
        return sorted(ids)


auth = AuthManager()


def get_owner_only_msg() -> str:
    return "👑 <b>Owner Only!</b> Ye command sirf bot owner use kar sakte hain."


def get_auth_success_msg(user_id: int, days: int = 0) -> str:
    dur = f"{days} din" if days and days > 0 else "Lifetime"
    return (
        "✅ <b>User Authorized!</b>\n"
        f"<blockquote>ID: <code>{user_id}</code>\nValidity: <b>{dur}</b></blockquote>"
    )


def get_deauth_success_msg(user_id: int) -> str:
    return f"❌ <b>User Deauthorized!</b>\n<blockquote>ID: <code>{user_id}</code></blockquote>"


async def notify_owner_new_user(bot, user):
    if not auth.owner_id or user.id == auth.owner_id:
        return
    try:
        await bot.send_message(
            auth.owner_id,
            f"🆕 <b>New User Joined</b>\n<blockquote>Name: {user.first_name}\n"
            f"Username: @{user.username if user.username else 'N/A'}\nID: <code>{user.id}</code></blockquote>",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass
