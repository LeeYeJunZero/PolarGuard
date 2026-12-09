"""Discord Activity HTTP endpoints, served alongside the bot."""
from datetime import timedelta
from asyncio import Lock
import os
import time

from aiohttp import ClientError, ClientSession, ClientTimeout, web

import bot_core
import raid
from token_game import today


async def start_activity(game, directory):
    client_id = os.environ["ACTIVITY_CLIENT_ID"]
    secret = os.environ["ACTIVITY_CLIENT_SECRET"]
    app = web.Application(client_max_size=8192)
    http = ClientSession(timeout=ClientTimeout(total=10))

    async def discord_json(method, endpoint, **kwargs):
        try:
            async with http.request(method, f"https://discord.com/api/v10/{endpoint}", **kwargs) as response:
                if response.status in (400, 401, 403):
                    raise web.HTTPUnauthorized(text="Discord 인증을 다시 진행하세요.")
                if response.status >= 400:
                    raise web.HTTPBadGateway(text="Discord API에 연결하지 못했습니다.")
                return await response.json()
        except (ClientError, TimeoutError) as exc:
            raise web.HTTPBadGateway(text="Discord API에 연결하지 못했습니다.") from exc

    async def payload(request):
        try:
            data = await request.json()
        except ValueError as exc:
            raise web.HTTPBadRequest(text="잘못된 요청입니다.") from exc
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="잘못된 요청입니다.")
        return data

    async def exchange(request):
        code = (await payload(request)).get("code")
        if not isinstance(code, str) or not code:
            raise web.HTTPBadRequest(text="Discord 인증 코드가 필요합니다.")
        token = await discord_json("POST", "oauth2/token", data={
            "client_id": client_id, "client_secret": secret,
            "grant_type": "authorization_code", "code": code,
        })
        return web.json_response({"access_token": token["access_token"]})

    timeout_locks = {}

    async def raid_timeout(guild, user, target):
        if target is None or (bot_core.PAUSE_CHECK is not None and bot_core.PAUSE_CHECK()):
            raise ValueError("지금은 타임아웃권을 쓸 수 없습니다.")
        async with timeout_locks.setdefault((guild.id, target), Lock()):
            try:
                member = await guild.fetch_member(target)
            except bot_core.discord.HTTPException as exc:
                raise ValueError("타임아웃 대상을 확인할 수 없습니다.") from exc
            now = bot_core.discord.utils.utcnow()
            until = max(member.timed_out_until or now, now) + timedelta(minutes=1)
            if until > now + timedelta(minutes=raid.TIMEOUT_STACK_MINUTES):
                raise ValueError(f"타임아웃은 현재 시각부터 최대 {raid.TIMEOUT_STACK_MINUTES}분까지 적용됩니다.")
            day = today()
            if not game.use_timeout(str(guild.id), user, target):
                return "방어권에 막혔습니다."
            try:
                await member.timeout(until, reason="북곰습격 타임아웃권")
            except bot_core.discord.HTTPException as exc:
                game.refund_timeout(str(guild.id), user, target, day)
                raise ValueError("타임아웃을 걸지 못해 타임아웃권을 돌려드렸습니다.") from exc
        return "타임아웃 1분 적용"

    known = {}

    async def identify(request):
        """The Discord user behind a request. Remembered for five minutes: asking Discord every time made every action late."""
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            raise web.HTTPUnauthorized(text="Discord 인증이 필요합니다.")
        guild_id = request.match_info["guild"]
        if not guild_id.isascii() or not guild_id.isdigit() or len(guild_id) > 20:
            raise web.HTTPBadRequest(text="Discord 서버에서 Activity를 실행하세요.")
        guild = bot_core.client.get_guild(int(guild_id))
        if guild is None:
            raise web.HTTPForbidden(text="PolarGuard가 연결된 서버에서 실행하세요.")
        now = time.monotonic()
        for key in [key for key, (until, *_) in known.items() if until <= now]:
            del known[key]
        if (auth, guild.id) not in known:
            # Verify the token's application as well as the verified Discord identity.
            info = await discord_json("GET", "oauth2/@me", headers={"Authorization": auth})
            user = info.get("user", {}).get("id", "")
            if not user.isdigit() or info.get("application", {}).get("id") != client_id:
                raise web.HTTPForbidden(text="이 Activity의 Discord 인증이 필요합니다.")
            try:
                member = await guild.fetch_member(int(user))
            except bot_core.discord.HTTPException as exc:
                raise web.HTTPForbidden(text="서버 멤버를 확인할 수 없습니다.") from exc
            known[auth, guild.id] = now + 300, user, member.display_name
        return guild, *known[auth, guild.id][1:]

    def reply(state):
        response = web.json_response(state, headers={"Cache-Control": "no-store"})
        response.enable_compression()  # The fish catalogue makes it over 200 KB.
        return response

    async def player(request):
        guild, user, name = await identify(request)
        data = await payload(request) if request.method == "POST" else None
        guild_id = str(guild.id)
        # Only the watched user plays the main game; everyone else gets the raid side.
        target = next(iter(bot_core.TARGET_USER_IDS), None)
        if data is not None and data.get("action") == "live":
            game.report(guild_id, user, name, data)
            return web.json_response({"live": game.others(guild_id, user, target), "pvp": game.live_view(guild_id, user), "server_time": time.time()},
                                     headers={"Cache-Control": "no-store"})
        game.take_role(guild_id, user, "target" if target == int(user) else "raider")
        if target != int(user):
            message = None
            if data is not None:
                try:
                    if data.get("action") == "raid_timeout":
                        message = await raid_timeout(guild, user, target)
                    else:
                        message = game.raid_act(guild_id, user, data, target)
                    game.say(guild_id, user, data, message)
                except ValueError as exc:
                    raise web.HTTPBadRequest(text=str(exc)) from exc
            state = game.raid_view(guild_id, user, target)
            return reply({**state, "message": message})
        settings = bot_core.get_settings(guild.id)
        if settings["surveillance_mode"] == "token":
            bot_core.ensure_token_reset(settings)
        message = None
        if data is not None:
            try:
                message = game.act(guild_id, user, data)
                game.say(guild_id, user, data, message)
            except ValueError as exc:
                raise web.HTTPBadRequest(text=str(exc)) from exc
        # Tokens won in the game (tower bosses, live defences) go on top of today's chat budget.
        if settings["surveillance_mode"] == "token" and (grant := game.prepare_grant(guild_id, user)):
            applied = settings.setdefault("token_game_grants", {})
            key = str(user)
            previous = applied.get(key)
            if previous != grant["id"]:
                old_pool = settings.get("token_pool", 0)
                settings["token_pool"] = round(old_pool + grant["amount"], 1)
                applied[key] = grant["id"]
                try:
                    if bot_core.save_all_settings() is False:
                        raise OSError("게임 지급을 설정 파일에 저장하지 못했습니다.")
                except (OSError, ValueError):
                    settings["token_pool"] = old_pool
                    if previous is None:
                        del applied[key]
                    else:
                        applied[key] = previous
                    raise
            game.acknowledge_grant(guild_id, user, grant)
        state = game.view(guild_id, user)
        state.update(message=message, budget=bot_core.token_day_budget(settings),
                     balance=bot_core.token_available(settings), mode=settings["surveillance_mode"])
        return reply(state)

    async def index(request):
        return web.FileResponse(directory / "index.html")

    app.router.add_get("/", index)

    async def config(request):
        return web.json_response({"clientId": client_id})

    app.router.add_get("/api/config", config)
    app.router.add_post("/api/token", exchange)
    app.router.add_get("/api/game/{guild}", player)
    app.router.add_post("/api/game/{guild}", player)
    app.router.add_static("/assets/", directory / "assets")
    runner = web.AppRunner(app, access_log=None)
    try:
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", int(os.getenv("ACTIVITY_PORT", "8080"))).start()
    except BaseException:
        await runner.cleanup()
        await http.close()
        raise
    return runner, http
