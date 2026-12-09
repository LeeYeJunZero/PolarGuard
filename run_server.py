"""PolarGuard 서버용 실행 파일 (창 없이 리눅스에서 24시간 실행)

데스크톱 창(app.py / controller.py)이 하던 일 중 봇을 돌리는 데 필요한 부분만
그대로 옮겨온 실행 파일입니다. bot_core.py와 settings.py는 받은 소스 그대로 쓰고,
이 파일이 그 둘을 연결하고 토큰을 넣어 봇을 켭니다.

  - 토큰, 설정 파일 위치는 같은 폴더의 .env 에서 읽습니다. (.env.example 참고)
  - 설정 파일 형식은 데스크톱 버전과 똑같아서, 기존 settings.json 을 그대로 씁니다.
  - 금지어를 /금지어 추가 등으로 바꾸면 이 설정 파일에 자동 저장됩니다.
"""

import asyncio
import copy
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import discord

import bot_core
from settings import Store

BASE_DIR = Path(__file__).resolve().parent


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# ─────────────────────────────────────────────────────────────
# /봇 켜기|끄기
#   끄기: 오프라인으로 보이고 감시·처벌을 전부 멈춤 (설정 명령어는 계속 사용 가능)
#   켜기: 온라인으로 돌아오고 감시 다시 시작
#   (bot_core.py 는 건드리지 않고 여기서 명령어를 하나 더 붙임)
# ─────────────────────────────────────────────────────────────
def setup_presence_command(state_file: Path) -> None:
    from discord import app_commands

    paused = {"value": False}  # 지금 꺼져 있는지 (메모리에 들고 있어서 메시지마다 파일을 읽지 않음)

    def load_hidden() -> bool:
        try:
            return bool(json.loads(state_file.read_text(encoding="utf-8")).get("hidden", False))
        except (OSError, ValueError):
            return False

    def save_hidden(hidden: bool) -> None:
        try:
            state_file.write_text(json.dumps({"hidden": hidden}), encoding="utf-8")
        except OSError as exc:
            print(f"[표시] 상태 저장 실패: {exc}")

    def remember(hidden: bool) -> None:
        # 재접속(새 로그인) 때도 처음부터 이 상태로 들어가도록 기억시킴
        # → 오프라인 설정인데 재시작 직후 잠깐 온라인으로 보이는 것 방지
        try:
            bot_core.client._connection._status = "invisible" if hidden else None
        except AttributeError:
            pass

    async def apply(hidden: bool) -> None:
        paused["value"] = hidden
        remember(hidden)
        status = discord.Status.invisible if hidden else discord.Status.online
        await bot_core.client.change_presence(status=status)

    paused["value"] = load_hidden()
    remember(paused["value"])  # 첫 접속부터 저장된 상태로

    # 메시지 검사 앞에 "꺼져 있으면 건너뛰기"를 끼워 넣음
    # (bot_core 의 on_message / on_message_edit 가 이 함수를 불러서 감시함)
    original_check = bot_core.check_message

    async def check_message(message):
        if paused["value"]:
            return
        await original_check(message)

    bot_core.check_message = check_message

    @bot_core.client.tree.command(name="봇", description="봇을 켜거나 끕니다. 끄면 오프라인으로 보이고 감시를 멈춥니다.")
    @app_commands.describe(설정="켜기: 온라인 + 감시 / 끄기: 오프라인 + 감시 멈춤 (설정 명령어는 계속 사용 가능)")
    @app_commands.choices(설정=bot_core.ON_OFF_CHOICES)
    async def presence_setting(interaction: discord.Interaction, 설정: app_commands.Choice[str]):
        if not bot_core.has_manage_permission(interaction):
            await bot_core.permission_error(interaction)
            return
        hidden = 설정.value == "off"
        save_hidden(hidden)
        await apply(hidden)
        print(f"[봇] {interaction.user} → {'끄기 (오프라인, 감시 멈춤)' if hidden else '켜기 (온라인, 감시 시작)'}")
        if hidden:
            msg = ("🤖 봇: **🔴 꺼짐** · 오프라인으로 보이고 감시를 멈췄습니다.\n"
                   "금지어 추가 같은 설정 명령어는 계속 쓸 수 있고, 켜면 바로 적용됩니다.")
        else:
            msg = "🤖 봇: **🟢 켜짐** · 온라인으로 돌아왔고 감시를 다시 시작합니다."
        await interaction.response.send_message(msg, ephemeral=True)

    # 다시 접속할 때마다(재시작, 재연결) 저장해 둔 표시 상태를 다시 적용
    original_ready = bot_core.on_ready

    @bot_core.client.event
    async def on_ready():
        await original_ready()
        hidden = load_hidden()
        await apply(hidden)
        print(f"[봇] 현재 상태: {'꺼짐 (오프라인, 감시 멈춤)' if hidden else '켜짐 (온라인, 감시 중)'}")

    # /봇 끄기(일시정지) 상태를 bot_core 가 참고할 수 있게 콜백 주입 (리액션 토큰 차감 등)
    bot_core.PAUSE_CHECK = lambda: paused["value"]

    # 제어 통로(클로)가 /봇 켜기·끄기를 재사용할 수 있게 핵심 함수를 돌려준다.
    return apply, save_hidden, paused


# ─────────────────────────────────────────────────────────────
# PC 제어 통로 (클로) — 서버 로컬 파일 큐로 일부 명령을 대신 실행
#   ~/polarguard/clau/inbox/<id>.json  : PC(클로)가 SSH로 명령을 넣음
#   ~/polarguard/clau/outbox/<id>.json : 봇이 결과를 씀
#   접근 경로는 SSH 키뿐 → '소유자' 권한으로 간주. 화이트리스트 명령만 실행.
_CLAU_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,40}$")
_CLAU_ERR_MSG = {
    "guild_required": "서버가 여러 개라 어느 서버인지 지정해야 해요",
    "guild_not_found": "그 서버를 못 찾았어요",
    "bad_guild_id": "서버 ID가 올바르지 않아요",
    "no_guild": "봇이 들어가 있는 서버가 없어요",
}


def setup_clau_channel(base_dir: Path, apply_fn, save_hidden_fn, paused) -> None:
    clau = base_dir / "clau"
    inbox = clau / "inbox"
    outbox = clau / "outbox"
    for d in (inbox, outbox):
        try:
            d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, 0o700)
        except OSError as exc:
            print(f"[클로] 디렉터리 준비 실패: {exc}")

    recent_ids = []  # 최근 처리한 id (같은 id 재실행 방지)

    def remember_id(cid):
        recent_ids.append(cid)
        if len(recent_ids) > 300:
            del recent_ids[:len(recent_ids) - 300]

    def guilds_info():
        return [{"id": g.id, "name": g.name} for g in bot_core.client.guilds]

    def resolve_guild(args):
        # 반환: (guild|None, error_code|None, extra|None)
        gid = args.get("guild_id")
        guilds = list(bot_core.client.guilds)
        if gid is not None:
            try:
                gid = int(gid)
            except (TypeError, ValueError):
                return None, "bad_guild_id", None
            g = bot_core.client.get_guild(gid)
            if g is None:
                return None, "guild_not_found", None
            return g, None, None
        if len(guilds) == 1:
            return guilds[0], None, None
        if not guilds:
            return None, "no_guild", None
        return None, "guild_required", guilds_info()

    async def clau_log(guild, action_text):
        # /로그채널 이 켜져 있으면 "사용자: 클로(PC)" 로 기록
        try:
            s = bot_core.get_settings(guild.id)
            cid = s.get("log_channel_id")
            if not cid:
                return
            ch = bot_core.client.get_channel(int(cid))
            if ch is None:
                return
            embed = discord.Embed(title="📋 명령어 사용 로그", colour=0x5865F2)
            embed.add_field(name="사용자", value="클로(PC)", inline=False)
            embed.add_field(name="명령어", value=f"`{action_text}`", inline=True)
            embed.timestamp = discord.utils.utcnow()
            await ch.send(embed=embed)
        except Exception as exc:
            print(f"[클로] 로그 전송 실패: {exc}")

    async def _dispatch(cmd, args):
        # 반환: (ok, message, data, error)
        if cmd == "status":
            guilds = []
            for g in bot_core.client.guilds:
                s = bot_core.get_settings(g.id)
                bot_core.ensure_token_reset(s)
                guilds.append({
                    "id": g.id, "name": g.name,
                    "mode": s.get("surveillance_mode"),
                    "timeout_minutes": s.get("punish_timeout_minutes"),
                    "punish_delete": s.get("punish_delete"),
                    "log_channel": bool(s.get("log_channel_id")),
                    "token_pool": s.get("token_pool", 0),
                    "token_advance": s.get("token_advance", 0),
                    "token_available": bot_core.token_available(s),
                    "token_budget_today": bot_core.token_day_budget(s),
                })
            data = {
                "paused": bool(paused["value"]),
                "watch_count": len(bot_core.TARGET_USER_IDS),
                "watch_ids": [str(u) for u in bot_core.TARGET_USER_IDS],
                "guild_count": len(bot_core.client.guilds),
                "guilds": guilds,
            }
            if guilds:  # 서버 1곳 전제 — 맨 앞 서버 값을 최상위로도 노출
                data["mode"] = guilds[0]["mode"]
                data["token_pool"] = guilds[0]["token_pool"]
                data["token_advance"] = guilds[0]["token_advance"]
                data["token_available"] = guilds[0]["token_available"]
                data["token_budget_today"] = guilds[0]["token_budget_today"]
            msg = (f"봇 {'꺼짐' if data['paused'] else '켜짐'}, "
                   f"감시 대상 {data['watch_count']}명, 서버 {data['guild_count']}개")
            return True, msg, data, None

        if cmd in ("bot_on", "bot_off"):
            hidden = (cmd == "bot_off")
            save_hidden_fn(hidden)
            await apply_fn(hidden)
            msg = "봇 껐어요 (오프라인, 감시 멈춤)" if hidden else "봇 켰어요 (온라인, 감시 시작)"
            return True, msg, {"paused": hidden}, None

        if cmd == "timeout_targets":
            try:
                minutes = float(args.get("minutes"))
            except (TypeError, ValueError):
                return False, "시간(분) 값이 올바르지 않아요", None, "bad_minutes"
            if not (0 < minutes <= 40320):
                return False, "시간은 0 초과 40320분 이하여야 해요", None, "bad_minutes"
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            if not bot_core.TARGET_USER_IDS:
                return False, "감시 대상이 없어요", None, "no_targets"
            done, skipped = await bot_core.apply_timeout_targets(g, minutes, "클로(PC)")
            await clau_log(g, f"타임아웃 {bot_core.format_timeout(minutes)}")
            msg = f"{bot_core.format_timeout(minutes)} 타임아웃, 적용 {len(done)}명"
            if skipped:
                msg += f", 건너뜀 {len(skipped)}명"
            return True, msg, {"done": [str(u) for u in done], "skipped": skipped}, None

        if cmd == "untimeout_targets":
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            if not bot_core.TARGET_USER_IDS:
                return False, "감시 대상이 없어요", None, "no_targets"
            done, skipped = await bot_core.clear_timeout_targets(g, "클로(PC)")
            await clau_log(g, "타임아웃 해제")
            msg = f"타임아웃 해제 {len(done)}명"
            if skipped:
                msg += f", 실패 {len(skipped)}명"
            return True, msg, {"done": [str(u) for u in done], "skipped": skipped}, None

        if cmd == "set_mode":
            mode = args.get("mode")
            if mode not in ("token", "punish"):
                return False, "mode 는 token 또는 punish 여야 해요", None, "bad_mode"
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            await bot_core.set_surveillance_mode(g, mode)  # 설정 저장 + 명령 표시 재동기화
            msg = "토큰제한 모드로 전환" if mode == "token" else "감시처벌 모드로 전환"
            return True, msg, {"mode": mode}, None

        if cmd == "token_add":
            amount = args.get("amount")
            try:
                if isinstance(amount, bool):
                    raise ValueError
                amount = int(amount)
            except (TypeError, ValueError):
                return False, "amount 는 정수여야 해요", None, "bad_amount"
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            s = bot_core.get_settings(g.id)
            bot_core.ensure_token_reset(s)
            new_pool = max(0, round(s.get("token_pool", 0) + amount, 1))
            s["token_pool"] = new_pool
            bot_core.save_all_settings()
            if new_pool > 0:
                await bot_core.release_token_timeout(g)
            msg = f"토큰 {'+' if amount >= 0 else ''}{amount}, 현재 {new_pool}"
            return True, msg, {"amount": amount, "pool": new_pool}, None

        if cmd == "banned_add":
            word = args.get("word")
            if not isinstance(word, str):
                return False, "word 가 없어요", None, "bad_word"
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            ok, count, error = bot_core.add_banned_word(g.id, word)
            if not ok:
                return False, "금지어가 비어 있어요", None, error
            await clau_log(g, f"금지어 추가 {word.strip()}")
            return True, f"금지어 추가: {word.strip()} (총 {count}개)", {"word": word.strip(), "count": count}, None

        if cmd == "banned_remove":
            word = args.get("word")
            if not isinstance(word, str):
                return False, "word 가 없어요", None, "bad_word"
            g, err, extra = resolve_guild(args)
            if err:
                return False, _CLAU_ERR_MSG.get(err, "서버를 특정할 수 없어요"), ({"guilds": extra} if extra else None), err
            ok, count, error = bot_core.remove_banned_word(g.id, word)
            if not ok:
                m = "그 금지어가 없어요" if error == "not_found" else "금지어가 비어 있어요"
                return False, m, {"count": count}, error
            await clau_log(g, f"금지어 삭제 {word.strip()}")
            return True, f"금지어 삭제: {word.strip()} (총 {count}개)", {"word": word.strip(), "count": count}, None

        return False, "알 수 없는 명령이에요", None, "unknown_cmd"

    # ── 제어 통로 명령 목록(catalog) + args 검증 + 차단 래퍼 ──
    #   핸들러 로직은 위 _dispatch 그대로. 새 명령을 추가하면 _dispatch 와 CLAU_CATALOG 둘 다 갱신할 것.
    CLAU_CATALOG = [
        {"name": "status", "desc_ko": "봇 상태·감시 대상·토큰 잔여를 알려줘요",
         "args": [], "danger": False, "examples_ko": ["상태 알려줘", "봇 상태"]},
        {"name": "bot_on", "desc_ko": "봇을 켜요(온라인, 감시 시작)",
         "args": [], "danger": False, "examples_ko": ["봇 켜줘"]},
        {"name": "bot_off", "desc_ko": "봇을 꺼요(오프라인, 감시 멈춤)",
         "args": [], "danger": True, "examples_ko": ["봇 꺼줘"]},
        {"name": "timeout_targets", "desc_ko": "감시 대상 전원을 N분 타임아웃해요",
         "args": [{"name": "minutes", "type": "float", "required": True, "min": 0, "max": 40320, "desc_ko": "분(소수 가능, 0.5=30초, 0 초과)"},
                  {"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": True, "examples_ko": ["다들 5분 타임아웃", "1분 타임아웃"]},
        {"name": "untimeout_targets", "desc_ko": "감시 대상 전원의 타임아웃을 풀어요",
         "args": [{"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": False, "examples_ko": ["타임아웃 풀어줘"]},
        {"name": "set_mode", "desc_ko": "감시 법칙을 토큰/감시처벌로 바꿔요",
         "args": [{"name": "mode", "type": "enum", "required": True, "values": ["token", "punish"], "desc_ko": "token 또는 punish"},
                  {"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": True, "examples_ko": ["토큰모드로", "감시모드로"]},
        {"name": "token_add", "desc_ko": "공용 토큰을 늘리거나 줄여요",
         "args": [{"name": "amount", "type": "int", "required": True, "min": -100000, "max": 100000, "desc_ko": "양수=추가, 음수=감소"},
                  {"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": False, "examples_ko": ["토큰 100 추가", "토큰 50 빼"]},
        {"name": "banned_add", "desc_ko": "금지어를 추가해요",
         "args": [{"name": "word", "type": "str", "required": True, "desc_ko": "추가할 단어"},
                  {"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": False, "examples_ko": ["금지어 추가 바보"]},
        {"name": "banned_remove", "desc_ko": "금지어를 삭제해요",
         "args": [{"name": "word", "type": "str", "required": True, "desc_ko": "삭제할 단어"},
                  {"name": "guild_id", "type": "int", "required": False, "desc_ko": "서버가 여럿일 때만"}],
         "danger": False, "examples_ko": ["금지어 삭제 바보"]},
    ]
    _CLAU_BY_NAME = {c["name"]: c for c in CLAU_CATALOG}
    bot_core.CLAU_COMMAND_NAMES = [c["name"] for c in CLAU_CATALOG]

    def _validate_args(spec, args):
        for a in spec["args"]:
            name = a["name"]
            present = name in args and args[name] is not None
            if a.get("required") and not present:
                return f"'{name}' 값이 필요해요"
            if not present:
                continue
            v = args[name]
            t = a["type"]
            if t in ("int", "float"):
                try:
                    if isinstance(v, bool):
                        raise ValueError
                    num = int(v) if t == "int" else float(v)
                except (TypeError, ValueError):
                    return f"'{name}' 는 {'정수' if t == 'int' else '숫자'}여야 해요"
                if "min" in a and num < a["min"]:
                    return f"'{name}' 는 {a['min']} 이상이어야 해요"
                if "max" in a and num > a["max"]:
                    return f"'{name}' 는 {a['max']} 이하여야 해요"
            elif t == "str":
                if not isinstance(v, str):
                    return f"'{name}' 는 문자여야 해요"
            elif t == "bool":
                if not isinstance(v, bool):
                    return f"'{name}' 는 true/false 여야 해요"
            elif t == "enum":
                if v not in a.get("values", []):
                    return f"'{name}' 는 {a.get('values')} 중 하나여야 해요"
        return None

    def _build_catalog():
        disabled = set(bot_core.CLAU_DISABLED or [])
        cmds = []
        for c in CLAU_CATALOG:
            cmds.append({
                "name": c["name"], "desc_ko": c["desc_ko"], "args": c["args"],
                "danger": c["danger"], "examples_ko": c["examples_ko"],
                "enabled": c["name"] not in disabled,
            })
        basis = json.dumps({"c": CLAU_CATALOG, "d": sorted(disabled)}, ensure_ascii=False, sort_keys=True)
        version = hashlib.md5(basis.encode("utf-8")).hexdigest()[:12]
        return True, f"명령 {len(cmds)}개", {"version": version, "commands": cmds}, None

    async def handle(cmd, args):
        if cmd == "catalog":
            return _build_catalog()
        # status / catalog 는 끌 수 없음. 그 외는 차단 목록 확인.
        if cmd != "status" and cmd in set(bot_core.CLAU_DISABLED or []):
            return False, "그 명령은 꺼져 있어요", None, "disabled"
        spec = _CLAU_BY_NAME.get(cmd)
        if spec is None:
            return False, "알 수 없는 명령이에요", None, "unknown_cmd"
        verr = _validate_args(spec, args)
        if verr:
            return False, verr, None, "bad_args"
        return await _dispatch(cmd, args)

    def write_result(cid, ok, cmd, message, data, error):
        payload = {"id": cid, "ok": ok, "cmd": cmd, "message": message, "data": data, "error": error}
        tmp = outbox / f"{cid}.json.tmp"
        final = outbox / f"{cid}.json"
        try:
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, final)
        except OSError as exc:
            print(f"[클로] 결과 쓰기 실패: {exc}")

    async def process_file(path):
        name_id = path.stem
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return
        try:
            path.unlink()  # 재처리 방지 위해 즉시 삭제
        except OSError:
            pass
        try:
            obj = json.loads(raw)
        except ValueError:
            if _CLAU_ID_RE.match(name_id):
                write_result(name_id, False, None, "명령 파일을 읽지 못했어요", None, "bad_json")
            return
        if not isinstance(obj, dict):
            return
        cid = obj.get("id") or name_id
        if not isinstance(cid, str) or not _CLAU_ID_RE.match(cid):
            return
        if cid in recent_ids:
            return
        ts = obj.get("ts")
        if not isinstance(ts, (int, float)) or (time.time() - ts) > 60:
            remember_id(cid)
            write_result(cid, False, obj.get("cmd"), "오래된 명령이라 무시했어요", None, "stale")
            return
        remember_id(cid)
        cmd = obj.get("cmd")
        args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
        print(f"[클로] 명령 cmd={cmd} args={args}")
        try:
            ok, message, data, error = await handle(cmd, args)
        except Exception as exc:
            print(f"[클로] 처리 예외: {exc}")
            ok, message, data, error = False, "처리 중 오류가 났어요", None, "exception"
        write_result(cid, ok, cmd, message, data, error)
        print(f"[클로] 결과 id={cid} ok={ok} error={error}")

    async def poll_loop():
        print(f"[클로] 제어 통로 폴링 시작: {inbox}")
        while True:
            try:
                for p in sorted(inbox.glob("*.json")):
                    await process_file(p)
                now = time.time()
                for p in outbox.glob("*.json"):
                    try:
                        if now - p.stat().st_mtime > 60:
                            p.unlink()
                    except OSError:
                        pass
            except Exception as exc:
                print(f"[클로] 폴링 예외: {exc}")
            await asyncio.sleep(1)

    # setup_presence_command 의 on_ready 뒤에 체인해서, 접속되면 폴링을 '한 번만' 시작
    prev_ready = bot_core.client.on_ready
    started = {"v": False}

    @bot_core.client.event
    async def on_ready():
        await prev_ready()
        if not started["v"]:
            started["v"] = True
            asyncio.create_task(poll_loop())
            asyncio.create_task(bot_core.token_enforce_loop())
            asyncio.create_task(bot_core.setup_command_visibility())

    # 반환값은 메인에선 안 쓰지만, 테스트에서 내부 함수를 호출할 수 있게 노출.
    return {"handle": handle, "process_file": process_file,
            "poll_loop": poll_loop, "inbox": inbox, "outbox": outbox}


def main() -> None:
    load_env(BASE_DIR / ".env")

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("[오류] .env 파일에 DISCORD_TOKEN=봇토큰 을 넣어주세요.")

    # 설정 파일 위치 (기본값: 이 폴더의 settings.json)
    settings_path = os.getenv("SETTINGS_FILE", str(BASE_DIR / "settings.json"))
    store = Store(settings_path)
    if store.load_error:
        sys.exit(f"[오류] 설정 파일을 읽지 못했습니다: {store.load_error}")

    # ── controller._load_core 와 같은 방식으로 봇에 설정 주입 ──
    config = store.snapshot()
    bot_core.TARGET_USER_IDS = copy.deepcopy(config["target_user_ids"])
    bot_core.TIMEOUT_MINUTES = config["timeout_minutes"]
    bot_core.DEFAULT_SETTINGS = copy.deepcopy(config["defaults"])
    bot_core.ALL_SETTINGS = copy.deepcopy(config["guilds"])
    bot_core.CLAU_DISABLED = copy.deepcopy(config.get("clau_disabled_commands", []))

    # ── 설정이 바뀌면(/금지어 추가 등) 파일에 저장 ──
    def changed():
        data = store.snapshot()
        data["guilds"] = copy.deepcopy(bot_core.ALL_SETTINGS)
        data["target_user_ids"] = copy.deepcopy(bot_core.TARGET_USER_IDS)
        data["clau_disabled_commands"] = copy.deepcopy(bot_core.CLAU_DISABLED)
        try:
            store.replace(data)
        except (OSError, ValueError) as exc:
            print(f"[설정] 저장 실패: {exc}")
            return False
        return True

    bot_core.SETTINGS_CALLBACK = changed

    apply_fn, save_hidden_fn, paused = setup_presence_command(Path(store.path).with_name("presence.json"))
    setup_clau_channel(BASE_DIR, apply_fn, save_hidden_fn, paused)

    print(f"[시작] 설정 파일: {store.path}")
    print(f"[시작] 감시 대상: {bot_core.TARGET_USER_IDS} / 타임아웃: {bot_core.TIMEOUT_MINUTES}분")

    try:
        if os.getenv("ACTIVITY_CLIENT_ID") or os.getenv("ACTIVITY_CLIENT_SECRET"):
            asyncio.run(run_with_activity(token, store))
        else:
            bot_core.client.run(token)
    except discord.LoginFailure:
        sys.exit("[오류] 로그인 실패: Discord 봇 토큰을 확인하세요.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("[오류] 연결 실패: Developer Portal에서 Message Content Intent를 켜세요.")


async def run_with_activity(token, store):
    from activity_server import start_activity
    from token_game import TokenGame

    directory = BASE_DIR / "activity" / "dist"
    if not all(os.getenv(key) for key in ("ACTIVITY_CLIENT_ID", "ACTIVITY_CLIENT_SECRET")):
        sys.exit("Activity에는 ACTIVITY_CLIENT_ID와 ACTIVITY_CLIENT_SECRET이 필요합니다.")
    if not (directory / "index.html").is_file():
        sys.exit("activity 폴더에서 npm install과 npm run build를 실행하세요.")
    game = TokenGame(store.path.with_name("token_game.json"))

    def target():
        return next(iter(bot_core.TARGET_USER_IDS), None)

    bot_core.TOKEN_WEAPON_EFFECTS = lambda guild_id: (0, None) if target() is None else game.effects(guild_id, target())
    bot_core.TOKEN_RUSH = lambda guild_id: round(game.rush(guild_id, target()), 1)
    bot_core.TOKEN_MEDIA_CUT = lambda guild_id, kind: game.media_cut(guild_id, target(), kind)
    bot_core.SCREEN_TOKENS = game.share_screen
    runner, http = await start_activity(game, directory)
    try:
        async with bot_core.client:
            await bot_core.client.start(token)
    finally:
        await runner.cleanup()
        await http.close()


if __name__ == "__main__":
    main()
