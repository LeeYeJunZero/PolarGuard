"""Validated, token-free settings shared by the desktop UI and bot worker."""
import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import threading
import time

FLAGS = {
    'emoji': '이모지',
    'image': '이미지',
    'mention': '멘션',
    'sticker': '스티커',
    'banned_words_enabled': '금지어',
}
RULES = dict.fromkeys(FLAGS, True) | {'banned_words': [], 'chosung_enabled': True, 'chosung_words': [], 'cheobeo_level': 0, 'punish_delete': True, 'punish_timeout_minutes': 5, 'log_channel_id': None, 'surveillance_mode': 'punish', 'token_weekday': 200, 'token_weekend': 300, 'token_cost_image': 50, 'token_cost_gif': 80, 'token_cost_sticker': 80, 'token_cost_emoji': 50, 'token_cost_mention': 30, 'token_cost_link': 30, 'token_chars_per_token': 3, 'token_pool': 0, 'token_reset_date': None, 'token_advance': 0, 'token_prepaid': 0, 'token_advance_date': None, 'token_budget_v2': True}

# 토큰제한법칙 관련 정수 설정 키 (0 이상 정수). chars_per_token 만 1 이상.
TOKEN_INT_KEYS = ('token_weekday', 'token_weekend', 'token_cost_image', 'token_cost_gif', 'token_cost_sticker', 'token_cost_emoji', 'token_cost_mention', 'token_cost_link', 'token_chars_per_token', 'token_pool', 'token_advance', 'token_prepaid')
BASE = {
    'version': 1,
    'target_user_ids': [],
    'timeout_minutes': 5,
    'defaults': RULES,
    'guilds': {},
    'clau_disabled_commands': [],
}


def snowflake(value):
    if (isinstance(value, bool)
            or not re.fullmatch('[0-9]{1,20}', str(value))
            or not 0 < int(value) < 18446744073709551616):
        raise ValueError('ID에는 Discord 사용자 또는 서버의 숫자 ID를 입력하세요.')
    return int(value)


def parse_ids(text):
    return list(dict.fromkeys(snowflake(v) for v in re.split('[,\\s]+', text.strip()) if v))


def validate_rules(data):
    if not isinstance(data, dict):
        raise ValueError('감지 설정은 JSON 객체여야 합니다.')
    result = copy.deepcopy(RULES)
    for key in FLAGS:
        if key not in data:
            continue
        if type(data[key]) is not bool:
            raise ValueError(f'{FLAGS[key]} 설정에는 true 또는 false만 사용할 수 있습니다.')
        result[key] = data[key]
    words = data.get('banned_words', [])
    if not isinstance(words, list) or any(not isinstance(w, str) or not w.strip() for w in words):
        raise ValueError('금지어에는 비어 있지 않은 문자열 목록을 입력하세요.')
    seen = set()
    result['banned_words'] = []
    for word in words:
        word = word.strip()
        if word.casefold() in seen:
            continue
        result['banned_words'].append(word)
        seen.add(word.casefold())
    if 'chosung_enabled' in data:
        if type(data['chosung_enabled']) is not bool:
            raise ValueError('초성 설정에는 true 또는 false만 사용할 수 있습니다.')
        result['chosung_enabled'] = data['chosung_enabled']
    chosung = data.get('chosung_words', [])
    if not isinstance(chosung, list) or any(not isinstance(w, str) or not w.strip() for w in chosung):
        raise ValueError('초성 금지어에는 비어 있지 않은 문자열 목록을 입력하세요.')
    seen_chosung = set()
    result['chosung_words'] = []
    for pattern in chosung:
        pattern = ''.join(pattern.split())
        if not pattern or pattern in seen_chosung:
            continue
        result['chosung_words'].append(pattern)
        seen_chosung.add(pattern)
    if 'cheobeo_enabled' in data and 'cheobeo_level' not in data:
        result['cheobeo_level'] = 2 if data['cheobeo_enabled'] else 0
    if 'cheobeo_level' in data:
        if type(data['cheobeo_level']) is not int or data['cheobeo_level'] not in (0, 1, 2, 3):
            raise ValueError('첩어 단계는 0(끄기), 1, 2, 3 중 하나여야 합니다.')
        result['cheobeo_level'] = data['cheobeo_level']
    if 'punish_delete' in data:
        if type(data['punish_delete']) is not bool:
            raise ValueError('메시지 삭제 설정에는 true 또는 false만 사용할 수 있습니다.')
        result['punish_delete'] = data['punish_delete']
    if 'punish_timeout_minutes' in data:
        value = data['punish_timeout_minutes']
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 40320:
            raise ValueError('타임아웃은 0~40320분 사이의 숫자여야 합니다. (0 = 끔, 소수 가능: 0.5 = 30초)')
        result['punish_timeout_minutes'] = value
    if 'log_channel_id' in data:
        if data['log_channel_id'] is None:
            result['log_channel_id'] = None
        else:
            result['log_channel_id'] = str(snowflake(data['log_channel_id']))
    if 'surveillance_mode' in data:
        if data['surveillance_mode'] not in ('punish', 'token'):
            raise ValueError("감시 법칙은 'punish' 또는 'token' 이어야 합니다.")
        result['surveillance_mode'] = data['surveillance_mode']
    for key in TOKEN_INT_KEYS:
        if key in data:
            value = data[key]
            fractional = key in ('token_pool', 'token_advance')
            valid = type(value) is int or (fractional and type(value) is float and math.isfinite(value))
            if not valid or value < 0:
                raise ValueError(f'{key} 은(는) 0 이상의 정수여야 합니다.')
            result[key] = round(value, 1) if fractional else value
    if "token_game_grants" in data:
        grants = data["token_game_grants"]
        if not isinstance(grants, dict) or not all(isinstance(key, str) and key.isdecimal() and
                isinstance(value, str) and re.fullmatch(r"[0-9a-f]{24}", value) for key, value in grants.items()):
            raise ValueError("게임 지급 기록이 올바르지 않습니다.")
        result["token_game_grants"] = dict(grants)
    if result['token_chars_per_token'] < 1:
        result['token_chars_per_token'] = 1
    for dkey in ('token_reset_date', 'token_advance_date'):
        if dkey in data:
            value = data[dkey]
            if value is None:
                result[dkey] = None
            elif isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                result[dkey] = value
            else:
                raise ValueError(f'{dkey} 는 YYYY-MM-DD 또는 null 이어야 합니다.')
    return result


def validate(data, current=None):
    if not isinstance(data, dict):
        raise ValueError('설정 파일은 JSON 객체여야 합니다.')
    if 'version' not in data:
        result = copy.deepcopy(current or BASE)
        guilds = data
    else:
        if type(data['version']) is not int or data['version'] != 1:
            raise ValueError('지원하지 않는 설정 버전입니다.')
        result = copy.deepcopy(BASE)
        ids = data.get('target_user_ids', [])
        if not isinstance(ids, list):
            raise ValueError('감시 대상은 ID 목록이어야 합니다.')
        result['target_user_ids'] = list(dict.fromkeys(snowflake(i) for i in ids))
        minutes = data.get('timeout_minutes', 5)
        if type(minutes) is not int or not 1 <= minutes <= 40320:
            raise ValueError('타임아웃은 1~40320분 사이의 정수여야 합니다.')
        result['timeout_minutes'] = minutes
        result['defaults'] = validate_rules(data.get('defaults', {}))
        guilds = data.get('guilds', {})
    if not isinstance(guilds, dict):
        raise ValueError('서버별 설정 형식이 잘못되었습니다.')
    result['guilds'] = {str(snowflake(k)): validate_rules(v) for k, v in guilds.items()}
    if 'clau_disabled_commands' in data:
        dc = data['clau_disabled_commands']
        if not isinstance(dc, list) or any(not isinstance(x, str) for x in dc):
            raise ValueError('clau_disabled_commands 는 문자열 목록이어야 합니다.')
        result['clau_disabled_commands'] = list(dict.fromkeys(dc))
    return result


def read_json(path, *, max_bytes=5_000_000):
    path = Path(path)
    if max_bytes is not None and path.stat().st_size > max_bytes:
        raise ValueError('설정 파일은 5MB 이하여야 합니다.')
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except ValueError:
        for copy_path in reversed(backups(path)):
            try:
                data = json.loads(copy_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            shutil.copy2(path, path.with_name(path.name + '.broken'))
            shutil.copy2(copy_path, path)
            print(f'[복구] {path.name} 이 깨져 있어 {copy_path.name} 으로 되돌렸습니다.')
            return data
        raise


_backed_up = {}


def backups(path):
    return sorted(path.with_name('backups').glob(f'{path.stem}-*{path.suffix}'))


def back_up(path):
    """Copy a save once an hour and keep the last 48 copies."""
    if time.time() - _backed_up.get(path, 0) < 3600:
        return
    _backed_up[path] = time.time()
    try:
        folder = path.with_name('backups')
        folder.mkdir(exist_ok=True)
        shutil.copy2(path, folder / f'{path.stem}-{time.strftime("%Y%m%d-%H%M%S")}{path.suffix}')
        for old in backups(path)[:-48]:
            old.unlink()
    except OSError as exc:
        print(f'[백업] 실패: {exc}')


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)
    back_up(path)


class Store:
    def __init__(self, path=None):
        if path:
            self.path = Path(path)
        else:
            self.path = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'PolarGuardAstra' / 'settings.json'
        self.lock = threading.RLock()
        self.data = copy.deepcopy(BASE)
        self.load_error = None
        try:
            if self.path.exists():
                self.data = validate(read_json(self.path))
        except (ValueError, OSError) as exc:
            self.load_error = str(exc)

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def replace(self, data):
        with self.lock:
            clean = validate(data)
            write_json(self.path, clean)
            self.data = clean
            return self.snapshot()
