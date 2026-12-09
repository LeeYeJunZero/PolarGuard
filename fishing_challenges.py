"""Text challenges for advanced fishing. The verification answer stays on the server."""
import base64
import secrets
import string
import struct
import zlib


PASSAGES = (
    "깊은 바다에서 거센 물살이 밀려오면 낚싯대를 낮추고 줄이 팽팽해질 때까지 기다린다. 물고기가 다시 움직일 때에는 무리하게 힘을 주지 않고, 파도가 잦아드는 순간에 맞춰 천천히 줄을 감아 안전한 얼음 위로 끌어올린다. 마지막까지 발밑과 낚싯바늘의 위치를 살피는 것이 중요하다.",
    "동이 트기 전부터 호숫가를 살피던 낚시꾼은 얼음 아래로 비치는 푸른빛을 발견했다. 서둘러 낚싯대를 당기는 대신 숨을 고르고, 찌가 두 번 흔들린 뒤에야 조심스럽게 줄을 감기 시작했다. 바람이 잦아들자 잔잔한 물결 사이로 커다란 물고기의 등이 모습을 드러냈다.",
    "눈보라가 그친 뒤 북쪽 어장에는 맑은 별빛이 내려앉았다. 오래 기다린 끝에 손끝으로 가벼운 떨림이 전해지자 낚시꾼은 자세를 낮추고 낚싯줄의 움직임을 살폈다. 물고기가 방향을 바꿀 때마다 줄을 조금씩 풀어 주며, 얼음 가장자리에 가까워질 때까지 침착하게 기다렸다.",
)

# Five columns of seven pixels for each uppercase letter.
GLYPHS = dict(zip(string.ascii_uppercase, (
    "7e1111117e", "7f49494936", "3e41414122", "7f4141221c", "7f49494941", "7f09090901",
    "3e4149497a", "7f0808087f", "00417f4100", "2040403f00", "7f08142241", "7f40404040",
    "7f020c027f", "7f0408107f", "3e4141413e", "7f09090906", "3e4151215e", "7f09192946",
    "2649494932", "01017f0101", "3f4040403f", "1f2040201f", "7f2018207f", "6314081463",
    "0304780403", "6151494543",
)))


def captcha(difficulty):
    length = 5 + difficulty // 2
    answer = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(length))
    width, height, scale = 28 * length + 12, 46, 4
    pixels = [bytearray([238] * width) for _ in range(height)]
    for index, char in enumerate(answer):
        left = 7 + index * 28 + secrets.randbelow(4)
        top = 9 + secrets.randbelow(9)
        for column, bits in enumerate(bytes.fromhex(GLYPHS[char])):
            for row in range(7):
                if bits & (1 << row):
                    for y in range(top + row * scale, top + (row + 1) * scale):
                        for x in range(left + column * scale, left + (column + 1) * scale):
                            pixels[y][x] = 23
    for _ in range(width * 2):
        y, x = secrets.randbelow(height), secrets.randbelow(width)
        if pixels[y][x] == 238:
            pixels[y][x] = 132 + secrets.randbelow(87)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    raw = zlib.compress(b"".join(b"\0" + row for row in pixels))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    return answer, "data:image/png;base64," + base64.b64encode(png).decode("ascii")
