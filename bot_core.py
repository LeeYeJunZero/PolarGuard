import os
import re
import time
import random
import asyncio
import datetime
from collections import deque

import discord
from discord import app_commands
import emoji

# ─────────────────────────────────────────────────────────────
# 감시 대상 사용자 ID 목록
TARGET_USER_IDS = []

# 타임아웃 시간 (분)
TIMEOUT_MINUTES = 5

# 클로(PC) 제어 통로 — 꺼둘 명령 이름 목록(전역). run_server 가 설정에서 주입/저장.
CLAU_DISABLED = []
# /봇 끄기(일시정지) 상태를 알려주는 콜백. run_server 가 주입. (리액션 토큰 차감 등에서 참고)
PAUSE_CHECK = None
# 제어 통로에서 실제 실행 가능한 명령 이름들. run_server(setup_clau_channel)가 채운다.
CLAU_COMMAND_NAMES = []

# 서버별 설정의 기본값
DEFAULT_SETTINGS = {
    'emoji': True,
    'image': True,
    'mention': True,
    'sticker': True,
    'banned_words_enabled': True,
    'banned_words': [],
    'chosung_enabled': True,
    'chosung_words': [],
    'cheobeo_level': 0,
    'punish_delete': True,
    'punish_timeout_minutes': 5,
    'log_channel_id': None,
    # ── 토큰제한법칙 ──
    'surveillance_mode': 'punish',   # 'punish'(감시처벌) | 'token'(토큰제한)
    'token_weekday': 200,            # 평일 예산
    'token_weekend': 300,            # 주말 예산
    'token_cost_image': 50,
    'token_cost_gif': 80,
    'token_cost_sticker': 80,
    'token_cost_emoji': 50,          # 유니코드/커스텀 이모지 1개당
    'token_cost_mention': 30,
    'token_cost_link': 30,
    'token_chars_per_token': 3,      # 공백 뺀 글자 N개당 1토큰(올림)
    'token_pool': 0,                 # 오늘 토큰(자정 리셋 시 그날 예산으로)
    'token_reset_date': None,        # 마지막 리셋 날짜(한국시간 YYYY-MM-DD)
    'token_advance': 0,              # 가불(내일 토큰 미리 땡긴) 잔여 — 오늘 토큰 다음에 사용
    'token_prepaid': 0,              # 가불로 땡긴 '총량'(정산 시 그날 예산에서 뺌)
    'token_advance_date': None,      # 가불을 정산할 날짜(= 땡길 때의 '내일')
}


# ─────────────────────────────────────────────────────────────
# 봇을 태그(멘션)하면 그 메시지에 이모지로 반응
#   - 아래 목록의 이모지 ID 중 하나를 무작위로 골라 '리액션'으로 답니다. (답장 아님)
#   - ⚠️ 봇이 '그 이모지가 있는 서버'에 들어가 있어야 실제로 달립니다.
#        외부 서버 이모지(봇이 멤버가 아님)는 자동으로 건너뜁니다 — 오류 없음.
#        → 내 서버에 이모지를 새로 올렸다면 그때 생긴 '새 ID'로 바꿔 넣으세요.
#   - 여기에 ID만 추가/삭제하면 됩니다. (한 줄에 하나, 끝에 쉼표)
MENTION_EMOJI_IDS = [
    1546777312614154291,
    1561115163879284826,
    1560020347049345044,
    1558183825694130276,
    1546791199355052102,
    1558165382655770644,
    1558170347713597481,
    1558170358782365847,
    1558170393783828660,
    1558170420673249395,
    1558170446610833428,
    1558170585224319070,
    1546782149468880926,
    1547088906183254097,
    1546782034494488576,
    1546782052198785206,
    1546782017176342599,
    1558169702868455474,
    1558169665543344219,
    1558169638683148518,
    1558169525206126632,
    1558165275126403263,
    1548684565659262986,
]

# 멘션 반응 속도 조절 (평소엔 빠르게, 도배가 들어오면 스스로 멈췄다가 복구)
MENTION_EMOJI_GAP = 2.5            # 평소 반응 사이 최소 간격(초)
MENTION_EMOJI_BURST_WINDOW = 25.0  # 이 시간(초) 안에
MENTION_EMOJI_BURST_LIMIT = 6      # 이 횟수 이상 반응했으면 '도배 상황'으로 보고 잠시 멈춤
#   → 멈춘 동안 새 기록이 안 쌓이므로, 윈도우가 지나면 자동으로 다시 반응합니다.

# 채널별 최근 반응 시각들 (deque, 메모리에만 보관 · 재시작하면 초기화)
_mention_emoji_times = {}


# 데스크톱 UI(controller.py)가 저장 콜백을 주입합니다. 단독 실행 시에는 아무 동작도 하지 않습니다.
SETTINGS_CALLBACK = lambda: None
TOKEN_WEAPON_EFFECTS = lambda guild_id: (0, None)
TOKEN_RUSH = lambda guild_id: 0  # 습격자 세트 효과: 토큰 소모 가속(%)
TOKEN_MEDIA_CUT = lambda guild_id, kind: 0  # 잠재능력: 글자를 뺀 항목별 비용 감소
SCREEN_TOKENS = None  # (guild_id, user_id, 차감할 분) -> 화공 토큰 정보. Activity 서버가 켜질 때 연결된다.
_share_checks = {}
_rush_owed = {}  # 서버별로 아직 빠지지 않은 0.1토큰 미만의 가속분


def save_all_settings():
    return SETTINGS_CALLBACK()


def get_settings(guild_id: int):
    guild_id = str(guild_id)

    if guild_id not in ALL_SETTINGS:
        ALL_SETTINGS[guild_id] = {
            'emoji': DEFAULT_SETTINGS['emoji'],
            'image': DEFAULT_SETTINGS['image'],
            'mention': DEFAULT_SETTINGS['mention'],
            'sticker': DEFAULT_SETTINGS['sticker'],
            'banned_words_enabled': DEFAULT_SETTINGS['banned_words_enabled'],
            'banned_words': list(DEFAULT_SETTINGS['banned_words']),
            'chosung_enabled': DEFAULT_SETTINGS['chosung_enabled'],
            'chosung_words': list(DEFAULT_SETTINGS['chosung_words']),
            'cheobeo_level': DEFAULT_SETTINGS['cheobeo_level'],
            'punish_delete': DEFAULT_SETTINGS['punish_delete'],
            'punish_timeout_minutes': DEFAULT_SETTINGS['punish_timeout_minutes'],
            'log_channel_id': DEFAULT_SETTINGS['log_channel_id'],
        }
        save_all_settings()

    settings = ALL_SETTINGS[guild_id]
    settings['_guild_id'] = guild_id

    changed = False

    for key in ('emoji', 'image', 'mention', 'sticker'):
        if key not in settings:
            settings[key] = DEFAULT_SETTINGS[key]
            changed = True

    if 'banned_words_enabled' not in settings:
        settings['banned_words_enabled'] = True
        changed = True

    if 'banned_words' not in settings:
        settings['banned_words'] = []
        changed = True

    if 'chosung_enabled' not in settings:
        settings['chosung_enabled'] = True
        changed = True

    if 'chosung_words' not in settings:
        settings['chosung_words'] = []
        changed = True

    if 'cheobeo_level' not in settings:
        settings['cheobeo_level'] = 2 if settings.pop('cheobeo_enabled', False) else 0
        changed = True

    if 'punish_delete' not in settings:
        settings['punish_delete'] = True
        changed = True

    if 'punish_timeout_minutes' not in settings:
        settings['punish_timeout_minutes'] = TIMEOUT_MINUTES
        changed = True

    if 'log_channel_id' not in settings:
        settings['log_channel_id'] = None
        changed = True

    # 토큰제한법칙 키 마이그레이션 (기존 서버 설정에 없으면 기본값 추가)
    for key in ('surveillance_mode', 'token_weekday', 'token_weekend', 'token_cost_image',
                'token_cost_gif', 'token_cost_sticker', 'token_cost_emoji', 'token_cost_mention',
                'token_cost_link', 'token_chars_per_token', 'token_pool', 'token_reset_date',
                'token_advance', 'token_prepaid', 'token_advance_date'):
        if key not in settings:
            settings[key] = DEFAULT_SETTINGS[key]
            changed = True

    # 예산 기본값이 평일 100 -> 200, 주말 500 -> 300 으로 바뀌었다. 옛 기본값 그대로인 서버만 한 번 바꾼다.
    if not settings.get('token_budget_v2'):
        for key, old, new in (('token_weekday', 100, 200), ('token_weekend', 500, 300)):
            if settings[key] == old:
                settings[key] = new
        settings.pop('token_weekday_200', None)
        settings['token_budget_v2'] = True
        changed = True

    if changed:
        save_all_settings()

    return settings


ALL_SETTINGS = {}


# ─────────────────────────────────────────────────────────────
# 감지 함수
CUSTOM_EMOJI_PATTERN = re.compile('<a?:[A-Za-z0-9_]+:\\d+>')


def contains_emoji(text: str) -> bool:
    if not text:
        return False
    if emoji.emoji_list(text):
        return True
    if CUSTOM_EMOJI_PATTERN.search(text):
        return True
    return False


IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tiff', '.tif', '.avif', '.heic', '.heif')


def contains_image(message: discord.Message) -> bool:
    for attachment in message.attachments:
        if attachment.content_type and attachment.content_type.startswith('image/'):
            return True
        filename = attachment.filename.lower()
        if filename.endswith(IMAGE_EXTENSIONS):
            return True
    for embed in message.embeds:
        if embed.image and embed.image.url:
            return True
        if embed.thumbnail and embed.thumbnail.url:
            return True
        if embed.video and embed.video.url:
            return True
    return False


def contains_mention(message: discord.Message) -> bool:
    if message.raw_mentions:
        return True
    if message.raw_role_mentions:
        return True
    if message.mention_everyone:
        return True
    return False


def contains_sticker(message: discord.Message) -> bool:
    return len(message.stickers) > 0


def find_banned_word(text: str, banned_words: list):
    if not text:
        return None
    text_lower = text.lower()
    for word in banned_words:
        if word.lower() in text_lower:
            return word
    return None


# 초성(자음) 리드 19개 (호환 자모 코드포인트)
CHOSUNG_LEADS = [chr(c) for c in (
    0x3131, 0x3132, 0x3134, 0x3137, 0x3138, 0x3139, 0x3141, 0x3142, 0x3143,
    0x3145, 0x3146, 0x3147, 0x3148, 0x3149, 0x314a, 0x314b, 0x314c, 0x314d, 0x314e,
)]


def to_chosung(text: str) -> str:
    # 한글 음절 → 첫 자음, 이미 자음(ㄱ~ㅎ)인 글자 → 그대로.
    # 그 외(공백·숫자·영문·기호)는 '경계'로 처리해 초성을 이어붙이지 않는다.
    # → 띄어쓰기/기호를 사이에 두고 떨어진 글자는 연속으로 보지 않음.
    #   예) 'ㅇㅇ' 는 '수박 을 안쪽에'("을"·"안"이 공백으로 분리)에 걸리지 않음.
    result = []
    for ch in text:
        code = ord(ch)
        if 0xac00 <= code <= 0xd7a3:
            result.append(CHOSUNG_LEADS[(code - 0xac00) // 588])
        elif 0x3131 <= code <= 0x314e:
            result.append(ch)
        else:
            result.append('\x00')
    return ''.join(result)


def find_chosung_word(text: str, chosung_words: list):
    if not text:
        return None
    chosung = to_chosung(text)
    if not chosung:
        return None
    for pattern in chosung_words:
        if pattern and pattern in chosung:
            return pattern
    return None


CHEOBEO_WORDS = [
    # 자르기·베기·마찰음
    '서걱서걱', '사각사각', '싹둑싹둑', '썩둑썩둑', '바삭바삭', '버석버석',
    '아삭아삭', '와작와작', '우적우적', '뽀드득뽀드득', '빠드득빠드득', '뿌드득뿌드득',
    '보드득보드득', '지지직', '치익', '쓱싹쓱싹', '슥슥', '쓱쓱',
    # 빛·반짝임
    '반짝반짝', '번쩍번쩍', '반들반들', '번들번들', '뻔쩍뻔쩍', '빤짝빤짝',
    '깜빡깜빡', '깜박깜박', '껌뻑껌뻑', '가물가물', '아른아른', '어른어른',
    '알록달록', '울긋불긋', '얼룩덜룩',
    # 구르기·움직임
    '데굴데굴', '때굴때굴', '뒹굴뒹굴', '떼굴떼굴', '대굴대굴', '깡충깡충',
    '껑충껑충', '폴짝폴짝', '펄쩍펄쩍', '팔짝팔짝', '콩콩', '통통',
    '껑충', '살랑살랑', '설렁설렁', '흔들흔들', '건들건들', '간들간들',
    '대롱대롱', '비틀비틀', '비실비실', '휘청휘청', '흐느적흐느적', '꾸물꾸물',
    '굼실굼실', '꿈틀꿈틀', '스멀스멀',
    # 물·액체
    '출렁출렁', '찰랑찰랑', '철렁철렁', '보글보글', '부글부글', '바글바글',
    '뽀글뽀글', '방울방울', '똑똑', '뚝뚝', '주르륵', '줄줄',
    '졸졸', '콸콸', '철철', '촐랑촐랑', '찰박찰박', '첨벙첨벙',
    '퐁당퐁당', '텀벙텀벙',
    # 소리·말
    '소곤소곤', '속닥속닥', '수군수군', '쑥덕쑥덕', '중얼중얼', '웅얼웅얼',
    '옹알옹알', '재잘재잘', '조잘조잘', '종알종알', '쫑알쫑알', '와글와글',
    '시끌시끌', '떠들썩', '왁자지껄', '두런두런', '도란도란', '쏙닥쏙닥',
    # 웃음·울음
    '히죽히죽', '싱글벙글', '방글방글', '벙글벙글', '생긋생긋', '싱긋싱긋',
    '방긋방긋', '빙긋빙긋', '배시시', '킬킬', '낄낄', '깔깔',
    '껄껄', '키득키득', '쿡쿡', '훌쩍훌쩍', '흑흑', '엉엉',
    '잉잉', '찔끔찔끔',
    # 심장·떨림
    '두근두근', '울렁울렁', '콩닥콩닥', '쿵쾅쿵쾅', '쿵쿵', '쾅쾅',
    '덜덜', '벌벌', '달달', '오들오들', '와들와들', '후들후들',
    '바들바들', '부들부들', '덜덜덜', '벌벌벌',
    # 두드림·충격음
    '뚝딱뚝딱', '똑딱똑딱', '탁탁', '착착', '척척', '톡톡',
    '툭툭', '탕탕', '땅땅', '딱딱', '딸깍딸깍', '달그락달그락',
    '덜그럭덜그럭', '달칵달칵', '덜컹덜컹', '덜컥덜컥',
    # 먹기·마시기
    '오물오물', '우물우물', '냠냠', '쩝쩝', '짭짭', '아귀아귀',
    '후루룩', '후루룩후루룩', '꿀꺽꿀꺽', '벌컥벌컥', '홀짝홀짝', '쪽쪽',
    '쭉쭉', '질겅질겅', '우걱우걱',
    # 질감·상태
    '뽀송뽀송', '보송보송', '포슬포슬', '푸석푸석', '까슬까슬', '꺼슬까슬',
    '매끈매끈', '미끈미끈', '반지르르', '번지르르', '미끌미끌', '끈적끈적',
    '찐득찐득', '쫀득쫀득', '쫄깃쫄깃', '말랑말랑', '몰랑몰랑', '물렁물렁',
    '보들보들', '포동포동', '탱글탱글', '꼬들꼬들', '바삭', '눅눅',
    '축축', '촉촉', '칙칙',
    # 잠·숨
    '쌔근쌔근', '색색', '쿨쿨', '드르렁드르렁', '새근새근', '콜록콜록',
    '쿨럭쿨럭', '킁킁', '훌쩍', '헉헉', '씩씩',
    # 모양·배열
    '꼬불꼬불', '구불구불', '꾸불꾸불', '삐뚤삐뚤', '비뚤비뚤', '올망졸망',
    '오밀조밀', '조롱조롱', '주렁주렁', '뾰족뾰족', '울퉁불퉁', '움푹움푹',
    '들쭉날쭉', '띄엄띄엄', '드문드문', '촘촘', '다닥다닥', '오목조목',
]


CHEOBEO_WORDS_LONG = [w for w in CHEOBEO_WORDS if len(w) >= 3]  # 1단계: 2글자 제외


def find_cheobeo_word(text: str, cheobeo_words: list):
    if not text:
        return None
    for word in cheobeo_words:
        if word in text:
            return word
    return None


# ─────────────────────────────────────────────────────────────
class ModerationClient(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        # 전역 동기화는 하지 않는다. 명령어 표시는 on_ready 에서 '감시 법칙(모드)'에
        # 맞춰 서버(guild) 단위로 동기화한다 (setup_command_visibility 참고).
        print('[Discord] 명령어 동기화는 on_ready 에서 모드별로 처리')


client = ModerationClient()


# ─────────────────────────────────────────────────────────────
def has_manage_permission(interaction: discord.Interaction):
    if interaction.guild is None:
        return False
    # 감시 대상은 서버 관리 권한이 있어도 모든 슬래시 명령어를 사용할 수 없습니다.
    if interaction.user.id in TARGET_USER_IDS:
        return False
    member = interaction.user
    if not isinstance(member, discord.Member):
        return False
    return member.guild_permissions.manage_guild or member.guild_permissions.administrator


async def permission_error(interaction: discord.Interaction):
    await interaction.response.send_message(
        '❌ 이 명령어를 사용하려면 **서버 관리 권한**이 필요합니다.',
        ephemeral=True,
    )


def is_guild_owner(interaction: discord.Interaction):
    # 최종 관리자(서버 소유자, 👑)인지
    return interaction.guild is not None and interaction.user.id == interaction.guild.owner_id


async def owner_only_error(interaction: discord.Interaction):
    await interaction.response.send_message(
        '❌ 이 명령어는 서버의 **최종 관리자(소유자 👑)** 만 사용할 수 있습니다.',
        ephemeral=True,
    )


def format_timeout(minutes):
    # 타임아웃 시간을 읽기 좋게: 0=끔, 1분 미만은 초로 표기 (0.5 → '30초', 1.5 → '1.5분 (90초)')
    if minutes <= 0:
        return '타임아웃 안 함'
    seconds = minutes * 60
    if seconds < 60:
        return f'{seconds:g}초'
    if minutes == int(minutes):
        return f'{int(minutes)}분'
    return f'{minutes:g}분 ({seconds:g}초)'


async def disconnect_from_voice(member, reason, actions):
    # 타임아웃 대상이 통화방에 있으면 '1회'만 연결을 끊는다.
    #  - 짧은 타임아웃은 디스코드가 통화방 연결을 안 끊어주는 경우가 있어 직접 끊어줌.
    #  - 반복하지 않으므로(한 번만 move_to(None)) 무한 반복/굴레는 생기지 않음.
    voice = getattr(member, 'voice', None)
    if voice is None or voice.channel is None:
        return  # 통화방에 없으면 아무것도 안 함
    try:
        await member.move_to(None, reason=reason)
        print('[성공] 통화방 연결 끊김 (1회)')
        actions.append('🔌 통화방 연결 끊김')
    except discord.Forbidden:
        print('[실패] 통화방 연결 끊기 권한 없음 (멤버 이동/Move Members 권한 필요)')
        actions.append('⚠️ 통화방 끊기 실패(권한 없음)')
    except discord.HTTPException as e:
        # 긴 타임아웃이라 디스코드가 먼저 통화방을 끊은 뒤면 '이미 나감'(400) 오류가 날 수 있음.
        # 이 경우 목표(끊김)는 이미 달성된 것이므로 '실패'로 남기지 않고 조용히 넘어간다.
        print(f'[알림] 통화방 끊기 건너뜀 (이미 나갔거나 일시 오류): {e}')


async def punish_message(message: discord.Message, reason: str, settings: dict):
    print('')
    print('=' * 60)
    print('[금지 메시지 감지]')
    print(f'사용자      : {message.author}')
    print(f'사용자 ID   : {message.author.id}')
    print(f'서버        : {message.guild}')
    print(f'채널        : {message.channel}')
    print(f'감지 사유   : {reason}')
    print(f'내용        : {message.content}')
    print(f'첨부파일    : {len(message.attachments)}')
    print(f'Embed       : {len(message.embeds)}')
    print(f'스티커      : {len(message.stickers)}')

    # 실제로 취한 조치를 모아서 로그 채널에도 남긴다 (삭제만 해도, 타임아웃 0분이어도 항상)
    actions = []

    if settings.get('punish_delete', True):
        try:
            await message.delete()
            print('[성공] 메시지 삭제')
            actions.append('🗑️ 메시지 삭제됨')
        except discord.NotFound:
            print('[알림] 메시지가 이미 삭제됨')
            actions.append('🗑️ 이미 삭제됨')
        except discord.Forbidden:
            print('[실패] 메시지 삭제 권한 없음')
            actions.append('⚠️ 삭제 실패(권한 없음)')
        except discord.HTTPException as e:
            print(f'[실패] 메시지 삭제 오류: {e}')
            actions.append('⚠️ 삭제 실패')
    else:
        print('[설정] 메시지 삭제 끔 — 삭제하지 않음')

    minutes = settings.get('punish_timeout_minutes', TIMEOUT_MINUTES)

    if minutes <= 0:
        print('[설정] 타임아웃 끔 — 타임아웃하지 않음')
    elif not isinstance(message.author, discord.Member):
        print('[실패] Discord Member 객체가 아님')
        actions.append('⚠️ 타임아웃 실패(멤버 아님)')
    else:
        try:
            await message.author.timeout(
                datetime.timedelta(minutes=minutes),
                reason=reason,
            )
            print(f'[성공] 타임아웃 적용: {format_timeout(minutes)}')
            actions.append(f'⏳ 타임아웃 {format_timeout(minutes)}')
            # 타임아웃 대상이 통화방에 있으면 1회 연결 끊기 (짧은 타임아웃 대비)
            await disconnect_from_voice(message.author, reason, actions)
        except discord.Forbidden:
            print('[실패] 타임아웃 권한 없음')
            print('봇 역할이 대상 사용자의 역할보다 위에 있는지 확인하세요.')
            actions.append('⚠️ 타임아웃 실패(권한 없음)')
        except discord.HTTPException as e:
            print(f'[실패] 타임아웃 오류: {e}')
            actions.append('⚠️ 타임아웃 실패')

    print('=' * 60)
    print('')

    # 타임아웃이 꺼져 있을 때(0분)만 로그 채널에 따로 기록한다.
    # 타임아웃이 켜져 있으면 디스코드 감사 로그에 사유가 남으므로 중복으로 남기지 않음.
    if minutes <= 0:
        await post_punish_log(message, reason, actions, settings)


async def post_punish_log(message: discord.Message, reason: str, actions: list, settings: dict):
    # /로그채널 로 지정한 채널이 있으면, 처벌 내용을 그 채널에 남긴다.
    channel_id = settings.get('log_channel_id')
    if not channel_id:
        return
    channel = client.get_channel(int(channel_id))
    if channel is None:
        return

    author = message.author
    content = message.content or '(텍스트 없음)'
    if len(content) > 1500:
        content = content[:1500] + ' …'

    # 실제로 삭제됐는지(실패 제외)에 따라 제목을 바꾼다.
    deleted = any(('삭제' in a) and ('실패' not in a) for a in actions)
    title = '🗑️ 메시지 삭제됨' if deleted else '🚫 금지 메시지 감지'

    # Quark 로그봇과 비슷한 양식: 상단에 유저 아바타+이름, 본문에 삭제된 내용
    embed = discord.Embed(title=title, description=content, colour=0xED4245)
    try:
        embed.set_author(name=str(author), icon_url=author.display_avatar.url)
    except Exception:
        embed.set_author(name=str(author))

    embed.add_field(name='작성자', value=author.mention, inline=True)
    embed.add_field(name='채널', value=f'<#{message.channel.id}>', inline=True)
    moderator = message.guild.me if message.guild is not None else None
    if moderator is not None:
        embed.add_field(name='처리한 봇', value=moderator.mention, inline=True)
    embed.add_field(name='사유', value=reason or '—', inline=False)
    if actions:
        embed.add_field(name='조치', value=' · '.join(actions), inline=False)
    embed.set_footer(text=f'ID: {author.id}')
    embed.timestamp = discord.utils.utcnow()
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as e:
        print(f'[로그] 처벌 로그 전송 실패: {e}')


def find_repeated_chunk(text: str):
    # 첩어 3단계: 2글자 이상 '덩어리'가 반복되면 잡는다.
    #  - '쓱쓱', 'ㅋㅋ' 처럼 한 글자만 반복한 건 제외 (덩어리에 서로 다른 글자가 2종 이상이어야 함)
    #  - '스윽스윽', '쿵쾅쿵쾅', '도배도배' 처럼 2글자+ 덩어리 반복은 감지
    #  - 띄어쓰기/줄바꿈은 무시: '뜨쁠 뜨쁠', '뜨쁠   뜨쁠' 도 '뜨쁠뜨쁠'로 보고 감지
    s = ''.join(text.split())[:300]
    n = len(s)
    for p in range(2, min(20, n // 2) + 1):
        for i in range(0, n - 2 * p + 1):
            chunk = s[i:i + p]
            if s[i + p:i + 2 * p] == chunk and len(set(chunk)) >= 2:
                return chunk
    return None


async def maybe_react_to_mention(message: discord.Message):
    # 서버 메시지 + 사람(봇 제외)만 대상
    if message.guild is None or message.author.bot:
        return
    # 봇이 직접 태그(멘션)된 메시지에만 반응
    if client.user is None or client.user not in message.mentions:
        return
    if not MENTION_EMOJI_IDS:
        return

    # 채널별 최근 반응 기록 가져오기
    now = time.monotonic()
    times = _mention_emoji_times.get(message.channel.id)
    if times is None:
        times = _mention_emoji_times[message.channel.id] = deque()
    # 윈도우(최근 N초) 밖의 오래된 기록은 버림
    cutoff = now - MENTION_EMOJI_BURST_WINDOW
    while times and times[0] < cutoff:
        times.popleft()

    # 도배 상황: 최근 윈도우 안에 너무 많이 반응했으면 잠시 멈춤
    # (멈추면 기록이 더 안 쌓이므로, 오래된 기록이 빠지면 저절로 다시 반응)
    if len(times) >= MENTION_EMOJI_BURST_LIMIT:
        return
    # 평소 간격: 직전 반응과 최소 MENTION_EMOJI_GAP 초는 벌림
    if times and now - times[-1] < MENTION_EMOJI_GAP:
        return

    # 봇이 실제로 쓸 수 있는 이모지만 추림
    # (get_emoji 는 '봇이 들어가 있는 서버'의 이모지만 찾습니다 → 못 쓰는 건 None 이라 제외)
    usable = [e for e in (client.get_emoji(i) for i in MENTION_EMOJI_IDS) if e is not None]
    if not usable:
        return  # 넣어둔 이모지를 봇이 아직 쓸 수 없음 — 조용히 넘어감

    emoji_obj = random.choice(usable)
    try:
        await message.add_reaction(emoji_obj)
        times.append(now)
    except discord.HTTPException as exc:
        print(f'[멘션반응] 이모지 반응 실패: {exc}')


# ─────────────────────────────────────────────────────────────
# 토큰제한법칙
#   감시 대상이 '공용 토큰'만큼만 채팅 가능. 토큰모드일 땐 금지어/첩어 감지는 끔.
#   텍스트: 공백 뺀 글자수 ÷ N(기본3) 올림. 이모지(유니코드+커스텀)/멘션/링크/이미지/GIF/스티커는 고정 비용.
#   부족하면: 메시지 삭제 + DM(차감 안 함). 풀이 0이면 자정(한국시간)까지 타임아웃.
_KST = datetime.timezone(datetime.timedelta(hours=9))
_CUSTOM_EMOJI_RE = re.compile(r'<a?:[A-Za-z0-9_]+:\d+>')
_MENTION_RE = re.compile(r'<@[!&]?\d+>')
_URL_RE = re.compile(r'https?://\S+')
_token_charged = {}  # 메시지 ID -> 이미 낸 토큰. 수정하면 늘어난 만큼만 더 받는다.


def _is_gif_url(u):
    u = u.lower()
    return u.endswith('.gif') or 'tenor.com' in u or 'giphy.com' in u


def media_cost(settings, kind):
    cost = int(settings.get(f'token_cost_{kind}', DEFAULT_SETTINGS[f'token_cost_{kind}']))
    return max(min(cost, 1), cost - TOKEN_MEDIA_CUT(settings.get('_guild_id'), kind))


def compute_token_cost(message, settings):
    content = message.content or ''
    cpt = max(1, int(settings.get('token_chars_per_token', 3)))

    n_custom = len(_CUSTOM_EMOJI_RE.findall(content))
    text = _CUSTOM_EMOJI_RE.sub(' ', content)
    n_mention = len(_MENTION_RE.findall(text))
    text = _MENTION_RE.sub(' ', text)
    urls = _URL_RE.findall(text)
    n_gif = sum(1 for u in urls if _is_gif_url(u))     # tenor/giphy/.gif 링크 = GIF
    n_link = len(urls) - n_gif
    text = _URL_RE.sub(' ', text)

    try:
        n_unicode = emoji.emoji_count(text)
        text = emoji.replace_emoji(text, replace='')
    except Exception:
        n_unicode = 0
    chars = len(re.sub(r'\s+', '', text))
    text_tokens = -(-chars // cpt)  # 올림
    _, text_rate = TOKEN_WEAPON_EFFECTS(settings.get('_guild_id'))
    if text_rate is not None:
        text_tokens = text_tokens * text_rate / 10

    n_image = 0  # 이미지와, GIF 가 아닌 모든 파일(동영상·음성 메시지·문서)
    for a in message.attachments:
        ct = (a.content_type or '').lower()
        fn = (a.filename or '').lower()
        if ct == 'image/gif' or fn.endswith('.gif'):
            n_gif += 1
        else:
            n_image += 1

    n_emoji = n_custom + n_unicode
    n_sticker = len(message.stickers)

    # (글자 비용, 나머지 비용)
    return (text_tokens,
            n_emoji * media_cost(settings, 'emoji')
            + n_mention * media_cost(settings, 'mention')
            + n_link * media_cost(settings, 'link')
            + n_image * media_cost(settings, 'image')
            + n_gif * media_cost(settings, 'gif')
            + n_sticker * media_cost(settings, 'sticker'))


def token_day_budget(settings, now=None):
    now = now or datetime.datetime.now(_KST)
    bonus, _ = TOKEN_WEAPON_EFFECTS(settings.get('_guild_id'))
    return int(settings['token_weekend'] if now.weekday() >= 5 else settings['token_weekday']) + bonus


def token_available(settings):
    # 지금 쓸 수 있는 총 토큰 = 오늘 토큰 + 가불 토큰
    return round(settings.get('token_pool', 0) + settings.get('token_advance', 0), 1)


def spend_tokens(settings, cost):
    # 오늘 토큰(token_pool) 먼저 쓰고, 모자라면 가불(token_advance)에서 뺀다. (cost <= available 가정)
    guild_id = settings.get('_guild_id')
    owed = round(_rush_owed.get(guild_id, 0) + cost * TOKEN_RUSH(guild_id) / 100, 6)
    extra = int(owed * 10) / 10
    _rush_owed[guild_id] = owed - extra
    cost = min(cost + extra, token_available(settings))
    pool = settings.get('token_pool', 0)
    adv = settings.get('token_advance', 0)
    if cost <= pool:
        settings['token_pool'] = round(pool - cost, 1)
    else:
        settings['token_pool'] = 0
        settings['token_advance'] = max(0, round(adv - (cost - pool), 1))


def ensure_token_reset(settings):
    # 한국시간 날짜가 바뀌면 리셋. 단, 그날로 '가불 정산일'이 잡혀 있으면 정산 처리.
    now = datetime.datetime.now(_KST)
    today = now.date().isoformat()
    if settings.get('token_reset_date') == today:
        return
    budget = token_day_budget(settings, now)
    prepaid = int(settings.get('token_prepaid', 0))
    advance = settings.get('token_advance', 0)
    if settings.get('token_advance_date') == today and prepaid > 0:
        # 가불 정산: (오늘 예산 - 땡긴 총량) + 남은 가불분 을 오늘 토큰으로. 가불 기록은 소멸.
        settings['token_pool'] = max(0, budget - prepaid) + advance
        print(f'[토큰] 가불 정산 리셋 → {settings["token_pool"]} '
              f'(예산 {budget} - 땡김 {prepaid} + 남은가불 {advance}) ({today})')
    else:
        # 일반 리셋 (지난 가불 기록은 버림)
        settings['token_pool'] = budget
        print(f'[토큰] 일일 리셋 → {budget} ({today})')
    settings['token_advance'] = 0
    settings['token_prepaid'] = 0
    settings['token_advance_date'] = None
    settings['token_reset_date'] = today
    save_all_settings()


def next_kst_midnight(now=None):
    now = now or datetime.datetime.now(_KST)
    tomorrow = (now + datetime.timedelta(days=1)).date()
    return datetime.datetime.combine(tomorrow, datetime.time(0, 0), tzinfo=_KST)


def token_cost_table(settings):
    cpt = int(settings.get('token_chars_per_token', 3))
    _, text_rate = TOKEN_WEAPON_EFFECTS(settings.get('_guild_id'))
    rate = 1 if text_rate is None else text_rate / 10
    rush = TOKEN_RUSH(settings.get('_guild_id'))
    return ((f"• 습격자 세트 효과: 토큰 소모 +{rush:g}%\n" if rush else "") +
            ("• 화면 공유: 1분당 화공 토큰 1\n" if SCREEN_TOKENS else "") +
            f"• 글자: {cpt}자 묶음당 {rate:g}토큰(묶음 수 올림)\n"
            f"• 이모지 {media_cost(settings, 'emoji')} · 멘션 {media_cost(settings, 'mention')} · 링크 {media_cost(settings, 'link')}\n"
            f"• 이미지·파일 {media_cost(settings, 'image')} · GIF {media_cost(settings, 'gif')} · 스티커 {media_cost(settings, 'sticker')}")


async def enforce_token_timeout(guild, settings):
    # 감시 대상 전원을 자정(한국시간)까지 타임아웃 (이미 걸린 사람은 건너뜀)
    until = next_kst_midnight()
    done = 0
    for uid in TARGET_USER_IDS:
        try:
            member = await guild.fetch_member(uid)
        except (discord.NotFound, discord.HTTPException):
            continue
        try:
            if member.is_timed_out():
                continue
            await member.timeout(until, reason='토큰 소진 — 자정까지 타임아웃')
            done += 1
        except discord.HTTPException:
            pass
    if done:
        print(f'[토큰] 소진 → {done}명 자정까지 타임아웃')


async def release_token_timeout(guild):
    # 토큰 소진으로 자정까지 걸린 타임아웃만 푼다. 그 뒤로 덧붙은 타임아웃권 시간은 남긴다.
    for uid in TARGET_USER_IDS:
        try:
            member = await guild.fetch_member(uid)
            if not member.is_timed_out():
                continue
            extra = member.timed_out_until - next_kst_midnight()
            if datetime.timedelta(seconds=-5) <= extra < datetime.timedelta(hours=1):
                await member.timeout(extra if extra.total_seconds() > 5 else None, reason='토큰 지급')
        except discord.HTTPException as exc:
            print(f'[토큰] 타임아웃 해제 실패: {exc}')


async def dm_insufficient(member, pool, cost, settings):
    try:
        await member.send(
            '⚠️ 토큰이 부족해 방금 보낸 메시지가 삭제됐어요.\n'
            f'• 이 메시지 비용: **{cost}토큰** / 현재 잔여: **{pool}토큰**\n'
            '• 자정(한국시간)에 다시 충전됩니다.'
        )
    except discord.HTTPException:
        pass  # DM 닫혀 있으면 조용히 넘어감


def _message_has_media(message):
    # 순수 텍스트가 아니면(스티커/이미지/GIF 첨부, 또는 이모지·멘션·링크 포함) True
    if message.attachments or message.stickers:
        return True
    content = message.content or ''
    if _CUSTOM_EMOJI_RE.search(content) or _MENTION_RE.search(content) or _URL_RE.search(content):
        return True
    try:
        return emoji.emoji_count(content) > 0
    except Exception:
        return False


def remember_charge(message_id, cost):
    _token_charged[message_id] = cost
    if len(_token_charged) > 2000:
        del _token_charged[next(iter(_token_charged))]


async def handle_token_message(message, settings):
    ensure_token_reset(settings)
    available = token_available(settings)
    charged = _token_charged.get(message.id, 0)
    text, media = compute_token_cost(message, settings)
    cost = round(text + media - charged, 1)
    if cost <= 0:
        return  # 비용 0(빈 내용, 늘어나지 않은 수정 등)은 통과

    if cost <= available:
        remember_charge(message.id, text + media)
        spend_tokens(settings, cost)
        save_all_settings()
        print(f'[토큰] {message.author} -{cost} → 잔여 {token_available(settings)}')
        if token_available(settings) == 0:
            await enforce_token_timeout(message.guild, settings)
        return

    # 부족 — 미디어(스티커/이미지/이모지 등) 포함이면 통과시키고 토큰 0으로, 순수 텍스트면 삭제
    #        (글자 비용만으로도 부족하면 이모지를 붙였어도 삭제)
    if _message_has_media(message) and text - charged <= available:
        remember_charge(message.id, text + media)
        settings['token_pool'] = 0
        settings['token_advance'] = 0
        save_all_settings()
        print(f'[토큰] {message.author} 부족이지만 미디어 포함 → 토큰 0, 전송 허용')
        await dm_insufficient_drain(message.author, available, cost)
        await enforce_token_timeout(message.guild, settings)
        return

    # 순수 텍스트 → 삭제 + DM (차감 안 함)
    print(f'[토큰] {message.author} 텍스트 부족(비용 {cost} > 잔여 {available}) → 삭제+DM')
    try:
        await message.delete()
    except discord.HTTPException:
        pass
    await dm_insufficient(message.author, available, cost, settings)
    if available == 0:
        await enforce_token_timeout(message.guild, settings)


async def dm_insufficient_drain(member, pool_before, cost):
    try:
        await member.send(
            'ℹ️ 토큰이 부족했지만 이 전송(스티커/이미지/이모지/리액션 등)은 통과시켰어요.\n'
            f'• 남아있던 **{pool_before}토큰**을 모두 써서 **0**이 됐습니다.\n'
            '• 자정(한국시간)에 다시 충전됩니다.'
        )
    except discord.HTTPException:
        pass


async def handle_token_reaction(payload):
    # 토큰모드에서 감시 대상이 '리액션(메시지에 이모지 달기)' 하면 이모지 토큰 차감.
    # 부족해도 리액션은 그대로 두고 남은 토큰을 0으로 만든다(미디어 규칙과 동일).
    if payload.guild_id is None or payload.user_id not in TARGET_USER_IDS:
        return
    if PAUSE_CHECK is not None and PAUSE_CHECK():
        return  # /봇 끄기 상태면 과금 안 함
    guild = client.get_guild(payload.guild_id)
    if guild is None:
        return
    settings = get_settings(guild.id)
    if settings.get('surveillance_mode') != 'token':
        return

    ensure_token_reset(settings)
    available = token_available(settings)
    cost = media_cost(settings, 'emoji')

    if cost <= available:
        spend_tokens(settings, cost)
        save_all_settings()
        print(f'[토큰] 리액션 {payload.user_id} -{cost} → 잔여 {token_available(settings)}')
        if token_available(settings) == 0:
            await enforce_token_timeout(guild, settings)
        return

    # 부족 → 리액션 유지, 토큰 0으로
    settings['token_pool'] = 0
    settings['token_advance'] = 0
    save_all_settings()
    print(f'[토큰] 리액션 부족 {payload.user_id} → 토큰 0(유지)')
    if payload.member is not None:
        await dm_insufficient_drain(payload.member, available, cost)
    await enforce_token_timeout(guild, settings)


async def charge_screen_share(guild):
    # 10초마다 호출. 화면 공유가 6번 확인될 때마다(1분) 화공 토큰 1개를 쓰고, 다 쓰면 통화방 연결을 끊는다.
    if SCREEN_TOKENS is None:
        return
    for uid in TARGET_USER_IDS:
        voices = (channel.voice_states.get(uid) for channel in (*guild.voice_channels, *guild.stage_channels))
        if not any(voice and voice.self_stream for voice in voices):
            continue
        checks = _share_checks[guild.id, uid] = _share_checks.get((guild.id, uid), 0) + 1
        if SCREEN_TOKENS(guild.id, uid, int(checks % 6 == 0))['left'] > 0:
            continue
        try:
            member = await guild.fetch_member(uid)
            actions = []
            await disconnect_from_voice(member, '화공 토큰 소진', actions)
            if '🔌 통화방 연결 끊김' in actions:
                await member.send('🔥 화공 토큰을 모두 써서 화면 공유를 끊었어요. 통화방에는 다시 들어올 수 있어요.')
        except discord.HTTPException:
            pass


async def token_enforce_loop():
    # 1분마다: 토큰모드 + 풀 0 이면 감시 대상 타임아웃 재적용(누가 풀어줘도 자정까지 다시)
    await client.wait_until_ready()
    print('[토큰] 소진 재적용 루프 시작 (10초 간격)')
    while True:
        try:
            paused = PAUSE_CHECK is not None and PAUSE_CHECK()  # /봇 끄기
            for guild in () if paused else client.guilds:
                settings = get_settings(guild.id)
                if settings.get('surveillance_mode') != 'token':
                    continue
                ensure_token_reset(settings)
                await charge_screen_share(guild)
                if token_available(settings) <= 0:
                    await enforce_token_timeout(guild, settings)
        except Exception as exc:
            print(f'[토큰] 재적용 루프 예외: {exc}')
        await asyncio.sleep(10)


# ─────────────────────────────────────────────────────────────
# 금지어 추가/삭제 공용 헬퍼 (슬래시 + 클로 제어 통로 공용)
def add_banned_word(guild_id, word):
    word = (word or '').strip()
    if not word:
        return False, 0, 'bad_word'
    settings = get_settings(guild_id)
    words = settings['banned_words']
    if any(w.casefold() == word.casefold() for w in words):
        return True, len(words), None
    words.append(word)
    save_all_settings()
    return True, len(words), None


def remove_banned_word(guild_id, word):
    word = (word or '').strip()
    if not word:
        return False, 0, 'bad_word'
    settings = get_settings(guild_id)
    words = settings['banned_words']
    for i, w in enumerate(words):
        if w.casefold() == word.casefold():
            del words[i]
            save_all_settings()
            return True, len(words), None
    return False, len(words), 'not_found'


async def check_message(message: discord.Message):
    if message.guild is None:
        return
    if message.author.bot:
        return

    if message.author.id not in TARGET_USER_IDS:
        return

    settings = get_settings(message.guild.id)

    # 토큰제한법칙이면 토큰 회계만 하고 기존 감지/처벌은 건너뜀
    if settings.get('surveillance_mode') == 'token':
        await handle_token_message(message, settings)
        return

    detected_reasons = []

    banned_word = None
    if settings['banned_words_enabled']:
        banned_word = find_banned_word(
            message.content,
            settings['banned_words'],
        )

    if banned_word:
        detected_reasons.append(f'금지어 사용: {banned_word}')

    chosung_word = None
    if settings['chosung_enabled']:
        chosung_word = find_chosung_word(
            message.content,
            settings['chosung_words'],
        )

    if chosung_word:
        detected_reasons.append(f'초성 금지어 감지: {chosung_word}')

    cheobeo_word = None
    cheobeo_level = settings['cheobeo_level']
    if cheobeo_level >= 1:
        pool = CHEOBEO_WORDS if cheobeo_level >= 2 else CHEOBEO_WORDS_LONG
        cheobeo_word = find_cheobeo_word(message.content, pool)
        if not cheobeo_word and cheobeo_level >= 3:
            cheobeo_word = find_repeated_chunk(message.content)

    if cheobeo_word:
        detected_reasons.append(f'첩어 사용: {cheobeo_word}')

    emoji_detected = contains_emoji(message.content)
    if settings['emoji'] and emoji_detected:
        detected_reasons.append('이모지 사용')

    image_detected = contains_image(message)
    if settings['image'] and image_detected:
        detected_reasons.append('이미지 사용')

    mention_detected = contains_mention(message)
    if settings['mention'] and mention_detected:
        detected_reasons.append('멘션 사용')

    sticker_detected = contains_sticker(message)
    if settings['sticker'] and sticker_detected:
        detected_reasons.append('스티커 사용')

    print(
        f'[검사] {message.author}'
        f' | 금지어={banned_word is not None}'
        f' | 초성={chosung_word is not None}'
        f' | 첩어={cheobeo_word is not None}'
        f' | 이모지={emoji_detected}'
        f' | 이미지={image_detected}'
        f' | 멘션={mention_detected}'
        f' | 스티커={sticker_detected}'
    )

    if not detected_reasons:
        return

    reason = ', '.join(detected_reasons)

    await punish_message(message, reason, settings)


# ─────────────────────────────────────────────────────────────
# 이벤트 핸들러
@client.event
async def on_ready():
    print('')
    print('=' * 40)
    print('Discord 감시 봇 실행 완료')
    print(f'봇: {client.user}')
    print(f'감시 대상: {TARGET_USER_IDS}')
    print(f'타임아웃: {TIMEOUT_MINUTES}분')
    print('=' * 40)
    print('')


@client.event
async def on_message(message: discord.Message):
    # 봇 태그 시 이모지 반응은 /봇 끄기(일시정지)와 무관하게 항상 작동
    await maybe_react_to_mention(message)
    await check_message(message)


@client.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    await check_message(after)


@client.event
async def on_raw_message_edit(payload: discord.RawMessageUpdateEvent):
    # 봇이 기억하지 못하는(재시작 전) 메시지의 수정. 고정이나 링크 미리보기도 여기로 오므로 방금 고친 것만 본다.
    edited = payload.message.edited_at
    if payload.cached_message is None and edited and discord.utils.utcnow() - edited < datetime.timedelta(minutes=1):
        await check_message(payload.message)


@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    # 토큰모드에서 감시 대상의 리액션(이모지 달기)도 이모지 토큰으로 차감
    await handle_token_reaction(payload)


# ─────────────────────────────────────────────────────────────
# 명령어 사용 로그 — /로그 활성화 로 지정한 채널에, 관리자가 쓴 명령어를 기록
def _flatten_options(options):
    # 슬래시 명령어의 입력값을 {이름: 값} 으로 펼침 (하위명령/그룹까지 재귀)
    result = {}
    for opt in options or []:
        if opt.get('type') in (1, 2):  # subcommand / subcommand group
            result.update(_flatten_options(opt.get('options')))
        else:
            result[opt['name']] = opt.get('value')
    return result


@client.event
async def on_app_command_completion(interaction, command):
    # 명령어가 정상 실행된 뒤 호출됨. 지정된 로그 채널이 있으면 그곳에 기록.
    if interaction.guild is None:
        return
    # 권한 없이 거부된 시도(일반 멤버·감시대상)는 기록하지 않음 — 실제 관리자 액션만.
    if not has_manage_permission(interaction) and not is_guild_owner(interaction):
        return
    try:
        settings = get_settings(interaction.guild.id)
    except Exception:
        return
    channel_id = settings.get('log_channel_id')
    if not channel_id:
        return
    channel = client.get_channel(int(channel_id))
    if channel is None:
        return

    member = interaction.user
    data = interaction.data or {}
    opts = _flatten_options(data.get('options'))
    opts_text = ', '.join(f'{k}: {v}' for k, v in opts.items()) if opts else '—'
    cmd = command.qualified_name if command is not None else (
        interaction.command.qualified_name if interaction.command else '?')

    embed = discord.Embed(title='📋 명령어 사용 로그', colour=0x5865F2)
    embed.add_field(
        name='사용자',
        value=f'{member.mention}\n닉네임: `{member.display_name}`\n계정: `{member}` (ID: {member.id})',
        inline=False,
    )
    embed.add_field(name='명령어', value=f'`/{cmd}`', inline=True)
    embed.add_field(name='입력값', value=opts_text, inline=True)
    embed.add_field(name='사용한 곳', value=f'<#{interaction.channel_id}>', inline=True)
    embed.timestamp = discord.utils.utcnow()
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as e:
        print(f'[로그] 로그 채널 전송 실패: {e}')


# ─────────────────────────────────────────────────────────────
# 금지어 명령어 그룹
banned_group = app_commands.Group(name='금지어', description='금지어를 관리합니다.')


@banned_group.command(name='추가', description='감지할 금지어를 추가합니다.')
@app_commands.describe(단어='추가할 금지어')
async def banned_add(interaction: discord.Interaction, 단어: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)

    word = 단어.strip()

    if not word:
        await interaction.response.send_message(
            '❌ 빈 단어는 추가할 수 없습니다.',
            ephemeral=True,
        )
        return

    for existing in settings['banned_words']:
        if existing.lower() == word.lower():
            await interaction.response.send_message(
                f'⚠️ `{word}`은(는) 이미 금지어입니다.',
                ephemeral=True,
            )
            return

    settings['banned_words'].append(word)
    save_all_settings()

    await interaction.response.send_message(
        f'✅ 금지어 `{word}`을(를) 추가했습니다.',
        ephemeral=True,
    )


@banned_group.command(name='제거', description='등록된 금지어를 제거합니다.')
@app_commands.describe(단어='제거할 금지어')
async def banned_remove(interaction: discord.Interaction, 단어: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)

    word = 단어.strip()

    found = None
    for existing in settings['banned_words']:
        if existing.lower() == word.lower():
            found = existing
            break

    if found is None:
        await interaction.response.send_message(
            f'❌ `{word}`은(는) 등록되어 있지 않습니다.',
            ephemeral=True,
        )
        return

    settings['banned_words'].remove(found)
    save_all_settings()

    await interaction.response.send_message(
        f'✅ 금지어 `{found}`을(를) 제거했습니다.',
        ephemeral=True,
    )


@banned_remove.autocomplete('단어')
async def banned_remove_autocomplete(interaction: discord.Interaction, current: str):
    if interaction.guild is None:
        return []

    settings = get_settings(interaction.guild.id)

    banned_words = settings['banned_words']
    current_lower = current.lower().strip()

    if not current_lower:
        matches = banned_words
    else:
        matches = [word for word in banned_words if current_lower in word.lower()]

    matches = matches[:25]

    return [
        app_commands.Choice(name=word[:100], value=word[:100])
        for word in matches
    ]


@banned_group.command(name='확인', description='현재 등록된 금지어를 확인합니다.')
async def banned_list(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)

    words = settings['banned_words']
    footer = f"감지 {'ON' if settings['banned_words_enabled'] else 'OFF'} · 총 {len(words)}개"

    if not words:
        embed = discord.Embed(title='🚫 금지어 목록', description='등록된 금지어가 없습니다.')
        embed.set_footer(text=footer)
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    # 가로로 슬래시(/) 나열 (세로+번호 방식보다 글자 수가 절반 정도)
    # 목록 상자 하나는 약 4000자, 메시지 전체는 6000자 제한 → 넘치면 상자를 나눔
    chunks = []
    current = ''
    shown = 0
    for word in words:
        sep = ' / ' if current else ''
        if len(current) + len(sep) + len(word) > 3900:
            chunks.append(current)
            current, sep = '', ''
        used = sum(len(c) for c in chunks) + len(current) + len(sep) + len(word)
        if used > 5500 or len(chunks) >= 10:
            break
        current += sep + word
        shown += 1
    if current:
        chunks.append(current)
    if shown < len(words):
        chunks[-1] += f'\n… 외 {len(words) - shown}개'

    embeds = [
        discord.Embed(title=f'🚫 금지어 목록 (총 {len(words)}개)' if i == 0 else None, description=chunk)
        for i, chunk in enumerate(chunks)
    ]
    embeds[-1].set_footer(text=footer)

    await interaction.response.send_message(embeds=embeds, ephemeral=True)


client.tree.add_command(banned_group)


# ─────────────────────────────────────────────────────────────
ON_OFF_CHOICES = [
    app_commands.Choice(name='켜기', value='on'),
    app_commands.Choice(name='끄기', value='off'),
]


@banned_group.command(name='설정', description='금지어 감지 기능을 켜거나 끕니다.')
@app_commands.describe(설정='금지어 감지 기능을 켜거나 끕니다.')
@app_commands.choices(설정=ON_OFF_CHOICES)
async def banned_setting(interaction: discord.Interaction, 설정: app_commands.Choice[str]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    enabled = 설정.value == 'on'
    settings['banned_words_enabled'] = enabled
    save_all_settings()

    state = '🟢 ON' if enabled else '🔴 OFF'
    await interaction.response.send_message(
        f'🚫 금지어 감지 기능: **{state}** · 등록된 금지어는 유지됩니다.',
        ephemeral=True,
    )


# ─────────────────────────────────────────────────────────────
# 초성 금지어 명령어 그룹
chosung_group = app_commands.Group(name='초성금지어', description='초성(자음) 금지어를 관리합니다.')


@chosung_group.command(name='추가', description='초성 금지어를 추가합니다. (예: ㄴㅁ → 네모/니모/누모 감지)')
@app_commands.describe(초성='추가할 초성 (자음만, 예: ㄴㅁ)')
async def chosung_add(interaction: discord.Interaction, 초성: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    pattern = ''.join(초성.split())

    if not pattern:
        await interaction.response.send_message('❌ 빈 초성은 추가할 수 없습니다.', ephemeral=True)
        return

    if any(not ('ㄱ' <= c <= 'ㅎ') for c in pattern):
        await interaction.response.send_message('❌ 초성은 자음(ㄱ~ㅎ)만 입력하세요. 예: ㄴㅁ', ephemeral=True)
        return

    for existing in settings['chosung_words']:
        if existing == pattern:
            await interaction.response.send_message(f'⚠️ `{pattern}`은(는) 이미 초성 금지어입니다.', ephemeral=True)
            return

    settings['chosung_words'].append(pattern)
    save_all_settings()
    await interaction.response.send_message(f'✅ 초성 금지어 `{pattern}`을(를) 추가했습니다.', ephemeral=True)


@chosung_group.command(name='삭제', description='등록된 초성 금지어를 삭제합니다.')
@app_commands.describe(초성='삭제할 초성')
async def chosung_remove(interaction: discord.Interaction, 초성: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    pattern = ''.join(초성.split())

    found = None
    for existing in settings['chosung_words']:
        if existing == pattern:
            found = existing
            break

    if found is None:
        await interaction.response.send_message(f'❌ `{pattern}`은(는) 등록되어 있지 않습니다.', ephemeral=True)
        return

    settings['chosung_words'].remove(found)
    save_all_settings()
    await interaction.response.send_message(f'✅ 초성 금지어 `{found}`을(를) 삭제했습니다.', ephemeral=True)


@chosung_remove.autocomplete('초성')
async def chosung_remove_autocomplete(interaction: discord.Interaction, current: str):
    if interaction.guild is None:
        return []

    settings = get_settings(interaction.guild.id)
    chosung_words = settings['chosung_words']
    current_clean = ''.join(current.split())

    if not current_clean:
        matches = chosung_words
    else:
        matches = [w for w in chosung_words if current_clean in w]

    matches = matches[:25]

    return [
        app_commands.Choice(name=w[:100], value=w[:100])
        for w in matches
    ]


@chosung_group.command(name='확인', description='현재 등록된 초성 금지어를 확인합니다.')
async def chosung_list(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    words = settings['chosung_words']
    footer = f"감지 {'ON' if settings['chosung_enabled'] else 'OFF'} · 총 {len(words)}개"

    if not words:
        embed = discord.Embed(title='🔤 초성 금지어 목록', description='등록된 초성 금지어가 없습니다.')
    else:
        text = ' / '.join(words)
        if len(text) > 3900:
            text = text[:3900] + '\n…'
        embed = discord.Embed(title=f'🔤 초성 금지어 목록 (총 {len(words)}개)', description=text)
    embed.set_footer(text=footer)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@chosung_group.command(name='설정', description='초성 금지어 감지 기능을 켜거나 끕니다.')
@app_commands.describe(설정='초성 금지어 감지 기능을 켜거나 끕니다.')
@app_commands.choices(설정=ON_OFF_CHOICES)
async def chosung_setting(interaction: discord.Interaction, 설정: app_commands.Choice[str]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    enabled = 설정.value == 'on'
    settings['chosung_enabled'] = enabled
    save_all_settings()

    state = '🟢 ON' if enabled else '🔴 OFF'
    await interaction.response.send_message(
        f'🔤 초성 금지어 감지 기능: **{state}** · 등록된 초성은 유지됩니다.',
        ephemeral=True,
    )


client.tree.add_command(chosung_group)


# ──────────────────────────────────────────────────────────────
# 첩어 명령어 그룹 — 목록은 코드에 고정(추가/삭제 없음), 단계로 적용 범위 조절
CHEOBEO_LEVELS = [
    app_commands.Choice(name='끄기', value=0),
    app_commands.Choice(name='1단계 (긴 첩어만)', value=1),
    app_commands.Choice(name='2단계 (2글자 포함)', value=2),
    app_commands.Choice(name='3단계 (등록 무관·연속 반복 감지)', value=3),
]

cheobeo_group = app_commands.Group(name='첩어', description='첩어(반복 의성어·의태어) 감지를 관리합니다.')


@cheobeo_group.command(name='설정', description='첩어 감지 단계를 설정합니다. (끄기 / 1 / 2 / 3단계)')
@app_commands.describe(단계='끄기 · 1단계(긴 첩어) · 2단계(2글자 포함) · 3단계(연속 반복 감지)')
@app_commands.choices(단계=CHEOBEO_LEVELS)
async def cheobeo_setting(interaction: discord.Interaction, 단계: app_commands.Choice[int]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    settings['cheobeo_level'] = 단계.value
    save_all_settings()

    if 단계.value == 0:
        msg = '🔁 첩어 감지: **🔴 꺼짐**'
    elif 단계.value == 1:
        msg = f'🔁 첩어 감지: **🟢 1단계** · 긴 첩어(3글자 이상) {len(CHEOBEO_WORDS_LONG)}개만 감지합니다.'
    elif 단계.value == 2:
        msg = f'🔁 첩어 감지: **🟢 2단계** · 2글자 포함 전체 {len(CHEOBEO_WORDS)}개를 감지합니다.'
    else:
        msg = ('🔁 첩어 감지: **🟢 3단계** · 2단계 전체 목록 + 등록 무관하게 **2글자 이상 덩어리가 '
               '반복**되면 감지합니다. 띄어쓰기는 무시해요. '
               '(예: 스윽스윽, 쿵쾅쿵쾅, "뜨쁠 뜨쁠" / 한 글자 반복 쓱쓱·ㅋㅋ는 제외)')
    await interaction.response.send_message(msg, ephemeral=True)


@cheobeo_group.command(name='확인', description='감지하는 첩어 기본 목록을 확인합니다.')
async def cheobeo_list_cmd(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    level = settings['cheobeo_level']
    label = {0: '🔴 꺼짐', 1: '🟢 1단계 (긴 첩어만)', 2: '🟢 2단계 (2글자 포함)', 3: '🟢 3단계 (연속 반복 감지)'}[level]
    short_count = len(CHEOBEO_WORDS) - len(CHEOBEO_WORDS_LONG)
    footer = (f"현재: {label} · 1단계 {len(CHEOBEO_WORDS_LONG)}개 / "
              f"2단계 {len(CHEOBEO_WORDS)}개 (2글자 {short_count}개는 2단계 전용)")

    chunks = []
    current = ''
    for word in CHEOBEO_WORDS:
        sep = ' / ' if current else ''
        if len(current) + len(sep) + len(word) > 3900:
            chunks.append(current)
            current = ''
            sep = ''
        current += sep + word
    if current:
        chunks.append(current)
    chunks = chunks[:10]

    embeds = [
        discord.Embed(title=f'🔁 첩어 기본 목록 (총 {len(CHEOBEO_WORDS)}개)' if i == 0 else None, description=chunk)
        for i, chunk in enumerate(chunks)
    ]
    embeds[-1].set_footer(text=footer)

    await interaction.response.send_message(embeds=embeds, ephemeral=True)


client.tree.add_command(cheobeo_group)


# ──────────────────────────────────────────────────────────────
# 처벌 방식 설정 (메시지 삭제 여부 / 타임아웃 시간) — 서버별로 적용
punish_group = app_commands.Group(name='처벌', description='감지됐을 때의 처벌 방식을 설정합니다.')


@punish_group.command(name='타임아웃', description='타임아웃 시간을 분 단위로 설정합니다. 소수 가능 (0.5=30초, 0=안 함)')
@app_commands.describe(분='타임아웃 시간(분). 소수 가능 — 0.5=30초, 0.1=6초, 0=안 함 (최대 40320분=28일)')
async def punish_timeout_cmd(interaction: discord.Interaction, 분: app_commands.Range[float, 0, 40320]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    settings['punish_timeout_minutes'] = 분
    save_all_settings()

    if 분 <= 0:
        msg = '⏱️ 타임아웃: **🔴 끔** · 타임아웃하지 않습니다. (삭제 설정은 그대로)'
    else:
        msg = f'⏱️ 타임아웃: **{format_timeout(분)}** 으로 설정했습니다.'
    await interaction.response.send_message(msg, ephemeral=True)


@punish_group.command(name='삭제', description='감지된 메시지를 삭제할지 설정합니다.')
@app_commands.describe(설정='켜기 = 메시지 삭제 / 끄기 = 삭제하지 않음')
@app_commands.choices(설정=ON_OFF_CHOICES)
async def punish_delete_cmd(interaction: discord.Interaction, 설정: app_commands.Choice[str]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    enabled = 설정.value == 'on'
    settings['punish_delete'] = enabled
    save_all_settings()

    state = '🟢 삭제함' if enabled else '🔴 삭제 안 함'
    await interaction.response.send_message(
        f'🗑️ 메시지 삭제: **{state}**',
        ephemeral=True,
    )


@punish_group.command(name='확인', description='현재 처벌 방식을 확인합니다.')
async def punish_show_cmd(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    minutes = settings['punish_timeout_minutes']

    embed = discord.Embed(title='⏱️ 처벌 방식')
    embed.add_field(
        name='🗑️ 메시지 삭제',
        value='🟢 삭제함' if settings['punish_delete'] else '🔴 삭제 안 함',
        inline=True,
    )
    embed.add_field(
        name='⏱️ 타임아웃',
        value='🔴 안 함' if minutes <= 0 else f'🟢 {format_timeout(minutes)}',
        inline=True,
    )
    if not settings['punish_delete'] and minutes <= 0:
        embed.set_footer(text='⚠️ 삭제·타임아웃 모두 꺼져 있어, 감지해도 로그만 남고 처벌은 하지 않습니다.')
    await interaction.response.send_message(embed=embed, ephemeral=True)


client.tree.add_command(punish_group)


# ─────────────────────────────────────────────────────────────
# 감시 대상(자동 처벌 대상) 관리 — 관리 권한이 있으면 ID로 추가/삭제
#   ⚠️ 감시 대상은 봇 전체(이 봇이 들어간 모든 서버) 공통 목록입니다.
watch_group = app_commands.Group(name='감시대상', description='감시 대상(자동 처벌 대상) 사용자를 관리합니다.')


def parse_user_id(text):
    # 입력에서 숫자만 뽑아 디스코드 ID로 해석 (원본 ID / <@123> / <@!123> 모두 허용)
    digits = re.sub(r'\D', '', text or '')
    if not (15 <= len(digits) <= 20):
        return None
    uid = int(digits)
    if not (0 < uid < 2 ** 64):
        return None
    return uid


@watch_group.command(name='추가', description='감시 대상에 사용자를 추가합니다. (관리자 전용)')
@app_commands.describe(아이디='추가할 디스코드 사용자 ID 또는 멘션')
async def watch_add(interaction: discord.Interaction, 아이디: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    uid = parse_user_id(아이디)
    if uid is None:
        await interaction.response.send_message(
            '❌ 올바른 디스코드 사용자 ID가 아닙니다. (숫자 ID나 멘션을 입력하세요)',
            ephemeral=True,
        )
        return

    if uid in TARGET_USER_IDS:
        await interaction.response.send_message(
            f'⚠️ <@{uid}> (`{uid}`) 은(는) 이미 감시 대상입니다.',
            ephemeral=True,
        )
        return

    TARGET_USER_IDS.append(uid)
    save_all_settings()
    await interaction.response.send_message(
        f'✅ 감시 대상에 추가했습니다: <@{uid}> (`{uid}`)\n현재 감시 대상 **{len(TARGET_USER_IDS)}명**',
        ephemeral=True,
    )


@watch_group.command(name='삭제', description='감시 대상에서 사용자를 제거합니다. (관리자 전용)')
@app_commands.describe(아이디='제거할 디스코드 사용자 ID 또는 멘션')
async def watch_remove(interaction: discord.Interaction, 아이디: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    uid = parse_user_id(아이디)
    if uid is None or uid not in TARGET_USER_IDS:
        await interaction.response.send_message(
            f'⚠️ `{아이디}` 은(는) 감시 대상에 없습니다.',
            ephemeral=True,
        )
        return

    TARGET_USER_IDS.remove(uid)
    save_all_settings()
    await interaction.response.send_message(
        f'🗑️ 감시 대상에서 제거했습니다: <@{uid}> (`{uid}`)\n현재 감시 대상 **{len(TARGET_USER_IDS)}명**',
        ephemeral=True,
    )


@watch_group.command(name='확인', description='현재 감시 대상 목록을 봅니다. (관리자 전용)')
async def watch_list_cmd(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    if not TARGET_USER_IDS:
        await interaction.response.send_message('👤 감시 대상이 없습니다.', ephemeral=True)
        return

    lines = '\n'.join(f'• <@{uid}> (`{uid}`)' for uid in TARGET_USER_IDS)
    embed = discord.Embed(title=f'👤 감시 대상 ({len(TARGET_USER_IDS)}명)', description=lines[:4000])
    await interaction.response.send_message(embed=embed, ephemeral=True)


client.tree.add_command(watch_group)


# ─────────────────────────────────────────────────────────────
# 감시 대상 전원 타임아웃/해제 — 공용 함수 (슬래시 명령 + PC 제어 통로가 함께 사용)
#   반환: (done, skipped)
#     done    = 성공한 사용자 ID 리스트
#     skipped = [{'id': int, 'reason': 'not_in_guild'|'fetch_error'|'forbidden'|'http_error'}]
async def apply_timeout_targets(guild, minutes, actor_label):
    delta = datetime.timedelta(minutes=minutes)
    done, skipped = [], []
    for uid in TARGET_USER_IDS:
        try:
            member = await guild.fetch_member(uid)
        except discord.NotFound:
            skipped.append({'id': uid, 'reason': 'not_in_guild'})
            continue
        except discord.HTTPException:
            skipped.append({'id': uid, 'reason': 'fetch_error'})
            continue
        try:
            await member.timeout(delta, reason=f'수동 타임아웃 by {actor_label}')
            done.append(uid)
        except discord.Forbidden:
            skipped.append({'id': uid, 'reason': 'forbidden'})
        except discord.HTTPException:
            skipped.append({'id': uid, 'reason': 'http_error'})
    return done, skipped


async def clear_timeout_targets(guild, actor_label):
    done, skipped = [], []
    for uid in TARGET_USER_IDS:
        try:
            member = await guild.fetch_member(uid)
        except discord.NotFound:
            continue  # 서버에 없으면 조용히 넘어감
        except discord.HTTPException:
            skipped.append({'id': uid, 'reason': 'fetch_error'})
            continue
        try:
            await member.timeout(None, reason=f'타임아웃 해제 by {actor_label}')
            done.append(uid)
        except discord.Forbidden:
            skipped.append({'id': uid, 'reason': 'forbidden'})
        except discord.HTTPException:
            skipped.append({'id': uid, 'reason': 'http_error'})
    return done, skipped


_SKIP_REASON_KO = {
    'not_in_guild': '서버에 없음',
    'fetch_error': '조회 오류',
    'forbidden': '권한 부족',
    'http_error': '오류',
}


def _skip_label(s):
    return f"<@{s['id']}>({_SKIP_REASON_KO.get(s.get('reason'), '오류')})"


# ─────────────────────────────────────────────────────────────
# 수동 타임아웃 (슬래시) — 감시 대상 '전원'에게 한 번에 타임아웃을 걸거나 해제
#   /타임아웃 분:1       → 감시 대상 전원 1분 타임아웃 (소수 가능: 0.5=30초)
#   /타임아웃해제        → 감시 대상 전원 타임아웃 해제
#   (감지 자동처벌과 무관한 수동 명령. /봇 끄기 상태와도 무관하게 동작)
@client.tree.command(name='타임아웃', description='감시 대상 전원에게 지정한 분(소수 가능)만큼 타임아웃을 겁니다. (클로전용)')
@app_commands.describe(분='타임아웃 시간(분). 소수 가능 — 0.5=30초, 1=1분, 60=1시간 (최대 40320분=28일)')
async def manual_timeout(interaction: discord.Interaction, 분: app_commands.Range[float, 0, 40320]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return
    if 분 <= 0:
        await interaction.response.send_message(
            '❌ 0보다 큰 값을 입력하세요. (해제는 `/타임아웃해제`)',
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)
    if not TARGET_USER_IDS:
        await interaction.followup.send(
            '⚠️ 감시 대상이 없습니다. `/감시대상 추가` 로 먼저 등록하세요.',
            ephemeral=True,
        )
        return

    done, skipped = await apply_timeout_targets(interaction.guild, 분, str(interaction.user))
    msg = f'⏱️ **{format_timeout(분)}** 타임아웃 — 적용 **{len(done)}명**'
    if done:
        msg += '\n✅ ' + ', '.join(f'<@{u}>' for u in done[:40])
    if skipped:
        msg += f'\n⚠️ 건너뜀 {len(skipped)}명: ' + ', '.join(_skip_label(s) for s in skipped[:40])
    await interaction.followup.send(msg, ephemeral=True)


@client.tree.command(name='타임아웃해제', description='감시 대상 전원의 타임아웃을 해제합니다. (클로전용)')
async def manual_untimeout(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    await interaction.response.defer(ephemeral=True)
    if not TARGET_USER_IDS:
        await interaction.followup.send('⚠️ 감시 대상이 없습니다.', ephemeral=True)
        return

    done, skipped = await clear_timeout_targets(interaction.guild, str(interaction.user))
    msg = f'🟢 타임아웃 해제 — **{len(done)}명**'
    if done:
        msg += '\n' + ', '.join(f'<@{u}>' for u in done[:40])
    if skipped:
        msg += f'\n⚠️ 실패 {len(skipped)}명: ' + ', '.join(_skip_label(s) for s in skipped[:40])
    await interaction.followup.send(msg, ephemeral=True)


# ─────────────────────────────────────────────────────────────
# 토큰제한법칙 명령어
SURVEILLANCE_CHOICES = [
    app_commands.Choice(name='토큰제한법칙 (토큰만큼만 채팅)', value='token'),
    app_commands.Choice(name='감시처벌법칙 (금지어·첩어 처벌)', value='punish'),
]
TOKEN_SETTING_CHOICES = [
    app_commands.Choice(name='평일 예산', value='token_weekday'),
    app_commands.Choice(name='주말 예산', value='token_weekend'),
    app_commands.Choice(name='이미지 비용', value='token_cost_image'),
    app_commands.Choice(name='GIF 비용', value='token_cost_gif'),
    app_commands.Choice(name='스티커 비용', value='token_cost_sticker'),
    app_commands.Choice(name='이모지 비용', value='token_cost_emoji'),
    app_commands.Choice(name='멘션 비용', value='token_cost_mention'),
    app_commands.Choice(name='링크 비용', value='token_cost_link'),
    app_commands.Choice(name='글자당(N자=1토큰)', value='token_chars_per_token'),
]


@client.tree.command(name='감시법칙', description='감시 법칙을 토큰제한/감시처벌 중에서 고릅니다. (관리자 전용)')
@app_commands.describe(모드='토큰제한법칙 또는 감시처벌법칙')
@app_commands.choices(모드=SURVEILLANCE_CHOICES)
async def surveillance_mode_cmd(interaction: discord.Interaction, 모드: app_commands.Choice[str]):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return
    await interaction.response.defer(ephemeral=True)
    await set_surveillance_mode(interaction.guild, 모드.value)  # 설정 저장 + 명령 표시 재동기화
    settings = get_settings(interaction.guild.id)
    if 모드.value == 'token':
        ensure_token_reset(settings)
        adv = settings.get('token_advance', 0)
        adv_line = f' (오늘 {settings["token_pool"]} + 가불 {adv})' if adv else ''
        msg = ('🎟️ 감시 법칙: **토큰제한법칙**\n'
               '금지어·첩어 처벌은 꺼지고, 감시 대상은 공용 토큰만큼만 채팅할 수 있습니다.\n'
               f'현재 잔여 **{token_available(settings)}토큰**{adv_line} (오늘 예산 {token_day_budget(settings)})\n'
               f'{token_cost_table(settings)}')
    else:
        msg = '🛡️ 감시 법칙: **감시처벌법칙** · 금지어·첩어 등 기존 감지/처벌로 돌아갑니다.'
    msg += '\n(이 모드에 맞게 보이는 명령어가 몇 초 뒤 갱신됩니다.)'
    await interaction.followup.send(msg, ephemeral=True)


@client.tree.command(name='토큰조절', description='공용 토큰 조절. 100/+100=추가, -100=감소, =100=그 값으로 설정 (관리자 전용)')
@app_commands.describe(값='예) 100 또는 +100(추가), -100(감소), =100(100으로 설정)')
async def token_adjust_cmd(interaction: discord.Interaction, 값: str):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return

    raw = (값 or '').strip().replace(' ', '')
    absolute = raw.startswith('=')
    body = raw[1:] if absolute else raw
    try:
        n = int(body)
    except ValueError:
        await interaction.response.send_message(
            '❌ 숫자를 입력하세요. 예) `100`, `+100`, `-100`, `=100`', ephemeral=True)
        return
    if not (-1000000 <= n <= 1000000):
        await interaction.response.send_message('❌ -1,000,000 ~ 1,000,000 범위로 입력하세요.', ephemeral=True)
        return

    settings = get_settings(interaction.guild.id)
    ensure_token_reset(settings)
    if absolute:
        new_pool = max(0, n)
        how = f'{n}(으)로 설정'
    else:
        new_pool = max(0, round(settings.get('token_pool', 0) + n, 1))
        how = f'+{n}' if n >= 0 else str(n)
    settings['token_pool'] = new_pool
    save_all_settings()
    await interaction.response.send_message(
        f'🎟️ 토큰 {how} → 현재 잔여 **{new_pool}토큰**', ephemeral=True)
    if new_pool > 0:
        await release_token_timeout(interaction.guild)


@client.tree.command(name='토큰확인', description='현재 토큰 잔여량과 비용표를 봅니다. (관리자 전용)')
async def token_check_cmd(interaction: discord.Interaction):
    if not has_manage_permission(interaction):
        await permission_error(interaction)
        return
    settings = get_settings(interaction.guild.id)
    ensure_token_reset(settings)
    mode = settings.get('surveillance_mode')
    head = '🎟️ 토큰제한법칙 ON' if mode == 'token' else '⚠️ 지금은 감시처벌법칙 (토큰 미적용)'
    embed = discord.Embed(title=head, colour=0x5865F2)
    embed.add_field(
        name='사용 가능 / 오늘 예산',
        value=(f"**{token_available(settings)}** / {token_day_budget(settings)}"
               f"  (오늘 {settings['token_pool']} + 가불 {settings.get('token_advance', 0)})\n"
               f"평일 {settings['token_weekday']} · 주말 {settings['token_weekend']}"),
        inline=False,
    )
    embed.add_field(name='비용', value=token_cost_table(settings), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@client.tree.command(name='잔여토큰', description='내(감시 대상) 남은 토큰과 항목별 비용을 봅니다.')
async def my_token_cmd(interaction: discord.Interaction):
    if interaction.user.id not in TARGET_USER_IDS:
        await interaction.response.send_message('이 명령은 감시 대상만 쓸 수 있어요.', ephemeral=True)
        return
    settings = get_settings(interaction.guild.id)
    if settings.get('surveillance_mode') != 'token':
        await interaction.response.send_message('지금은 토큰제한법칙이 아니에요. 자유롭게 채팅할 수 있어요.', ephemeral=True)
        return
    ensure_token_reset(settings)
    advance = settings.get('token_advance', 0)
    avail = token_available(settings)
    advance_line = f'  (오늘 {settings["token_pool"]} + 가불 {advance})' if advance else ''
    screen_line = ''
    if SCREEN_TOKENS is not None:
        screen = SCREEN_TOKENS(interaction.guild.id, interaction.user.id, 0)
        screen_line = f'🔥 화공 토큰: **{round(screen["left"], 1):g}** / {screen["max"]} (매일 +{screen["daily"]})\n'
    msg = (f'🎟️ 남은 토큰: **{avail}**{advance_line} (오늘 예산 {token_day_budget(settings)} · 감시 대상 공용)\n'
           f'{screen_line}'
           f'{token_cost_table(settings)}\n'
           '토큰이 떨어지면 메시지가 삭제되고 자정(한국시간)에 다시 충전돼요.\n'
           '`/토큰미리쓰기` 로 내일 토큰을 미리 땡겨 쓸 수 있어요.')
    await interaction.response.send_message(msg, ephemeral=True)


@client.tree.command(name='토큰설정', description='토큰 예산·비용을 바꿉니다. (최종 관리자 전용)')
@app_commands.describe(항목='바꿀 항목', 값='설정할 값(0 이상)')
@app_commands.choices(항목=TOKEN_SETTING_CHOICES)
async def token_config_cmd(interaction: discord.Interaction, 항목: app_commands.Choice[str], 값: app_commands.Range[int, 0, 1000000]):
    if not is_guild_owner(interaction):
        await owner_only_error(interaction)
        return
    key = 항목.value
    value = int(값)
    if key == 'token_chars_per_token' and value < 1:
        value = 1
    settings = get_settings(interaction.guild.id)
    settings[key] = value
    save_all_settings()
    await interaction.response.send_message(
        f'⚙️ 토큰 설정: **{항목.name}** = {value}', ephemeral=True)


@client.tree.command(name='토큰미리쓰기', description='내일 토큰을 미리 땡겨와 씁니다. (감시 대상 전용)')
@app_commands.describe(양='미리 땡겨올 토큰 수')
async def token_advance_cmd(interaction: discord.Interaction, 양: app_commands.Range[int, 1, 1000000]):
    if interaction.user.id not in TARGET_USER_IDS:
        await interaction.response.send_message('이 명령은 감시 대상만 쓸 수 있어요.', ephemeral=True)
        return
    settings = get_settings(interaction.guild.id)
    if settings.get('surveillance_mode') != 'token':
        await interaction.response.send_message('지금은 토큰제한법칙이 아니에요. 가불이 필요 없어요.', ephemeral=True)
        return
    ensure_token_reset(settings)
    now = datetime.datetime.now(_KST)
    tomorrow = now + datetime.timedelta(days=1)
    budget_tom = token_day_budget(settings, tomorrow)
    prepaid = int(settings.get('token_prepaid', 0))
    room = budget_tom - prepaid
    if room <= 0:
        await interaction.response.send_message(
            f'내일({tomorrow.date().isoformat()}) 토큰은 이미 전부 당겨왔어요. '
            f'(내일 예산 {budget_tom} · 이미 가불 {prepaid})\n'
            f'지금 사용 가능 토큰: **{token_available(settings)}**',
            ephemeral=True)
        return
    amt = min(int(양), room)
    settings['token_advance'] = round(settings.get('token_advance', 0) + amt, 1)
    settings['token_prepaid'] = prepaid + amt
    settings['token_advance_date'] = tomorrow.date().isoformat()
    save_all_settings()
    left_room = room - amt
    note = '' if amt == int(양) else f' (내일 남은 한도까지만 당겼어요)'
    await interaction.response.send_message(
        f'⏩ 내일 토큰 **{amt}개**를 미리 당겨왔어요.{note}\n'
        f'지금 사용 가능: **{token_available(settings)}** '
        f'(오늘 {settings["token_pool"]} + 가불 {settings["token_advance"]})\n'
        f'내일 더 당길 수 있는 토큰: {left_room} / {budget_tom}\n'
        '당겨 쓰고 남은 가불 토큰은 자정이 지나도 사라지지 않고 내일 예산과 합쳐져요.',
        ephemeral=True)


# ─────────────────────────────────────────────────────────────
# 감시 법칙(모드)에 따라 보이는 명령어를 다르게 — 서버(guild) 단위 동기화
#   공통: 항상 표시 / 감시처벌 전용 / 토큰 전용
#   모드 바뀌면 그 서버 명령을 다시 등록(sync) → 몇 초 안에 반영 (전역 등록 안 씀)
COMMON_CMDS = {'봇', '감시법칙', '감시대상', '타임아웃', '타임아웃해제', '설정확인', '로그채널', '클로명령'}
PUNISH_CMDS = {'금지어', '초성금지어', '첩어', '처벌', '이모지', '이미지', '멘션', '스티커'}
TOKEN_CMDS = {'토큰조절', '토큰확인', '잔여토큰', '토큰설정', '토큰미리쓰기'}

_all_commands = {}  # name -> command object (import 시점의 전역 명령들을 on_ready 때 수확)


async def _apply_guild_commands(guild, mode):
    # 해당 서버에 '이 모드에서 보여야 할' 명령만 올리고 동기화
    if not _all_commands:
        return  # 아직 수확 전이면 건드리지 않음(명령 사라짐 방지)
    wanted = COMMON_CMDS | (TOKEN_CMDS if mode == 'token' else PUNISH_CMDS)
    client.tree.clear_commands(guild=guild)
    for name, cmd in _all_commands.items():
        if name in wanted:
            client.tree.add_command(cmd, guild=guild, override=True)
    await client.tree.sync(guild=guild)


async def setup_command_visibility():
    # 접속 후 1회: 전역 명령을 수확 → 각 서버를 모드에 맞게 동기화 → 전역은 비움(중복 방지)
    try:
        if not _all_commands:
            for cmd in list(client.tree.get_commands()):
                _all_commands[cmd.name] = cmd
        if not _all_commands:
            print('[명령표시] 수확할 명령이 없음 — 건너뜀')
            return
        for guild in client.guilds:
            mode = get_settings(guild.id).get('surveillance_mode', 'punish')
            await _apply_guild_commands(guild, mode)
            print(f'[명령표시] "{guild.name}" {mode} 모드로 명령 동기화')
        # 서버 동기화가 끝난 뒤에만 전역을 비운다(실패 시 전역이 남아 폴백 가능)
        client.tree.clear_commands(guild=None)
        await client.tree.sync()
        print('[명령표시] 전역 명령 비움(서버 전용으로 전환 완료)')
    except Exception as exc:
        print(f'[명령표시] 설정 실패 → 전역 동기화로 폴백: {exc}')
        try:
            # 폴백: 전역에 남아 있는 명령들을 그대로 동기화(명령이 사라지지 않도록)
            if _all_commands:
                client.tree.clear_commands(guild=None)
                for cmd in _all_commands.values():
                    client.tree.add_command(cmd, override=True)
            await client.tree.sync()
        except Exception as exc2:
            print(f'[명령표시] 폴백 동기화도 실패: {exc2}')


async def set_surveillance_mode(guild, mode):
    # 감시 법칙 전환 공용 함수 — 슬래시(/감시법칙) 와 클로(set_mode) 둘 다 이걸 부른다.
    settings = get_settings(guild.id)
    settings['surveillance_mode'] = mode
    if mode == 'token':
        ensure_token_reset(settings)
    else:
        await release_token_timeout(guild)
    save_all_settings()
    try:
        await _apply_guild_commands(guild, mode)  # 모드에 맞게 명령 표시 갱신
    except Exception as exc:
        print(f'[명령표시] 모드 전환 재동기화 실패: {exc}')


# ─────────────────────────────────────────────────────────────
# 클로(PC) 제어 통로 명령 켜고 끄기 — /클로명령 (최종 관리자 전용)
CLAU_TOGGLE_CHOICES = [
    app_commands.Choice(name='목록 보기', value='list'),
    app_commands.Choice(name='끄기', value='off'),
    app_commands.Choice(name='켜기', value='on'),
]


@client.tree.command(name='클로명령', description='클로(PC)가 쓸 수 있는 봇 명령을 켜고 끕니다. (최종 관리자 전용)')
@app_commands.describe(동작='목록/끄기/켜기', 이름='끄기·켜기일 때 명령 이름 (예: timeout_targets)')
@app_commands.choices(동작=CLAU_TOGGLE_CHOICES)
async def clau_command_cmd(interaction: discord.Interaction, 동작: app_commands.Choice[str], 이름: str = None):
    if not is_guild_owner(interaction):
        await owner_only_error(interaction)
        return

    known = list(CLAU_COMMAND_NAMES)
    if 동작.value == 'list':
        lines = []
        for n in known:
            off = n in CLAU_DISABLED
            lines.append(f"{'🔴 꺼짐' if off else '🟢 켜짐'} · `{n}`")
        body = '\n'.join(lines) if lines else '(아직 등록된 명령이 없습니다 — 봇 접속 후 다시 시도)'
        embed = discord.Embed(title='🎛️ 클로 제어 통로 명령', description=body)
        embed.set_footer(text='status · catalog 는 끌 수 없습니다.')
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    name = (이름 or '').strip()
    if not name:
        await interaction.response.send_message('❌ 명령 이름을 입력하세요. (예: `timeout_targets`)', ephemeral=True)
        return
    if name in ('status', 'catalog'):
        await interaction.response.send_message('❌ `status`·`catalog` 는 끄거나 켤 수 없습니다.', ephemeral=True)
        return
    if known and name not in known:
        await interaction.response.send_message(
            f'❌ 그런 통로 명령이 없습니다. 가능한 이름: {", ".join(f"`{n}`" for n in known)}',
            ephemeral=True)
        return

    if 동작.value == 'off':
        if name not in CLAU_DISABLED:
            CLAU_DISABLED.append(name)
            save_all_settings()
        await interaction.response.send_message(f'🔴 클로 명령 `{name}` 끔 (클로가 쓸 수 없음)', ephemeral=True)
    else:  # on
        if name in CLAU_DISABLED:
            CLAU_DISABLED.remove(name)
            save_all_settings()
        await interaction.response.send_message(f'🟢 클로 명령 `{name}` 켬', ephemeral=True)


# ──────────────────────────────────────────────────────────────
# 로그 채널 설정 — /로그채널 하나로 토글 (서버 소유자 전용)
#   이 채널에서 쓰면 → 이 채널이 로그 채널이 됨
#   같은(로그) 채널에서 다시 쓰면 → 꺼짐
#   다른 채널에서 쓰면 → 그 채널로 옮겨짐
@client.tree.command(name='로그채널', description='이 채널을 명령어 로그 채널로 지정/해제합니다. (서버 소유자 전용)')
async def log_channel_toggle(interaction: discord.Interaction):
    if not is_guild_owner(interaction):
        await owner_only_error(interaction)
        return

    settings = get_settings(interaction.guild.id)
    current = settings.get('log_channel_id')
    here = str(interaction.channel_id)

    if current == here:
        settings['log_channel_id'] = None
        save_all_settings()
        await interaction.response.send_message('🛑 이 채널의 명령어 로그를 **껐습니다.**', ephemeral=True)
    else:
        settings['log_channel_id'] = here
        save_all_settings()
        if current:
            msg = (f'✅ 이제부터 이 채널(<#{interaction.channel_id}>)에 명령어 로그를 남깁니다.\n'
                   f'(이전 로그 채널 <#{current}> 에서 옮겨왔어요. 끄려면 이 채널에서 `/로그채널`을 다시 쓰세요.)')
        else:
            msg = (f'✅ 이제부터 이 채널(<#{interaction.channel_id}>)에 명령어 로그를 남깁니다.\n'
                   f'봇 켜기/끄기, 첩어, 이모지 등 관리 명령어를 누가 썼는지 기록돼요.\n'
                   f'끄려면 이 채널에서 `/로그채널`을 다시 쓰면 됩니다.')
        await interaction.response.send_message(msg, ephemeral=True)


def add_detection_toggle(name, key, icon):
    @client.tree.command(name=name, description=f'{name} 감지 기능을 켜거나 끕니다.')
    @app_commands.describe(설정='기능을 켜거나 끕니다.')
    @app_commands.choices(설정=ON_OFF_CHOICES)
    async def toggle(interaction: discord.Interaction, 설정: app_commands.Choice[str]):
        if not has_manage_permission(interaction):
            await permission_error(interaction)
            return
        enabled = 설정.value == 'on'
        get_settings(interaction.guild.id)[key] = enabled
        save_all_settings()
        await interaction.response.send_message(
            f'{icon} {name} 감지 기능: **{"🟢 ON" if enabled else "🔴 OFF"}**', ephemeral=True)


for toggle_row in (('이모지', 'emoji', '😀'), ('이미지', 'image', '🖼️'), ('멘션', 'mention', '📢'), ('스티커', 'sticker', '🏷️')):
    add_detection_toggle(*toggle_row)


@client.tree.command(name='설정확인', description='현재 감시 설정을 확인합니다. (누구나 사용 가능)')
async def show_settings(interaction: discord.Interaction):
    # 설정 확인은 권한 없이 누구나 사용 가능 (결과는 ephemeral이라 본인에게만 보임)
    settings = get_settings(interaction.guild.id)

    # 토큰제한법칙이면 토큰 설정 화면으로
    if settings.get('surveillance_mode') == 'token':
        ensure_token_reset(settings)
        embed = discord.Embed(title='🎟️ 감시 법칙: 토큰제한법칙', colour=0x5865F2)
        embed.add_field(
            name='👤 감시 대상',
            value=(', '.join(f'`{user_id}`' for user_id in TARGET_USER_IDS) or '없음')[:1024],
            inline=False,
        )
        embed.add_field(
            name='🎟️ 사용 가능 / 오늘 예산',
            value=(f"**{token_available(settings)}** / {token_day_budget(settings)}"
                   f"  (오늘 {settings['token_pool']} + 가불 {settings.get('token_advance', 0)})\n"
                   f"평일 {settings['token_weekday']} · 주말 {settings['token_weekend']}"),
            inline=False,
        )
        embed.add_field(name='💰 비용', value=token_cost_table(settings), inline=False)
        embed.add_field(name='ℹ️ 참고', value='토큰제한법칙에선 금지어·첩어 등 감지/처벌은 꺼져 있습니다.', inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    def state(value):
        return '🟢 ON' if value else '🔴 OFF'

    embed = discord.Embed(title='🛡️ 감시 법칙: 감시처벌법칙')

    embed.add_field(name='😀 이모지', value=state(settings['emoji']), inline=True)
    embed.add_field(name='🖼️ 이미지', value=state(settings['image']), inline=True)
    embed.add_field(name='📢 멘션', value=state(settings['mention']), inline=True)
    embed.add_field(name='🏷️ 스티커', value=state(settings['sticker']), inline=True)
    embed.add_field(
        name='🚫 금지어',
        value=f"{state(settings['banned_words_enabled'])} · {len(settings['banned_words'])}개",
        inline=True,
    )
    embed.add_field(
        name='🔤 초성',
        value=f"{state(settings['chosung_enabled'])} · {len(settings['chosung_words'])}개",
        inline=True,
    )
    embed.add_field(
        name='🔁 첩어',
        value={0: '🔴 꺼짐', 1: '🟢 1단계', 2: '🟢 2단계', 3: '🟢 3단계'}[settings['cheobeo_level']],
        inline=True,
    )
    embed.add_field(
        name='👤 감시 대상',
        value=(', '.join(f'`{user_id}`' for user_id in TARGET_USER_IDS) or '없음')[:1024],
        inline=False,
    )
    _del = '메시지 삭제' if settings['punish_delete'] else '삭제 안 함'
    _to = '타임아웃 안 함' if settings['punish_timeout_minutes'] <= 0 else f"{format_timeout(settings['punish_timeout_minutes'])} 타임아웃"
    embed.add_field(
        name='⏱️ 처벌',
        value=f'{_del} + {_to}',
        inline=False,
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)
