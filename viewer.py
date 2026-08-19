import argparse
import asyncio
import json
import logging
import os
import sys

import pygame
import websockets

from mapa import Map, Tiles

logging.basicConfig(level=logging.DEBUG)
logger_websockets = logging.getLogger("websockets")
logger_websockets.setLevel(logging.WARN)

logger = logging.getLogger("Map")
logger.setLevel(logging.DEBUG)

STAR = (3 * 16, 7 * 16)

DIGDUG = {
    "up": (2 * 16, 0),
    "left": (4 * 16, 0),
    "down": (7 * 16, 0),
    "right": (0, 0),
}
POOKA = {
    "up": (0, 9 * 16),
    "left": (0, 10 * 16),
    "down": (0, 10 * 16),
    "right": (0, 9 * 16),
}

POOKA_GHOST = {
    "up": (3 * 16, 9 * 16),
    "left": (3 * 16, 9 * 16),
    "down": (3 * 16, 9 * 16),
    "right": (3 * 16, 9 * 16),
}

FYGAR = {
    "up": (0, 15 * 16),
    "left": (0, 16 * 16),
    "down": (0, 16 * 16),
    "right": (0, 15 * 16),
}
ROCK = {
    0: (0, 24 * 16),
    1: (16, 24 * 16),
    2: (2 * 16, 24 * 16),
    3: (3 * 16, 24 * 16),
}

ROPE_EDGE = {  # index are Directions
    0: (0, 3 * 16),
    3: (6 * 16, 3 * 16),
    2: (4 * 16, 4 * 16),
    1: (3 * 16, 3 * 16),
}

FYGAR_FIRE = {
    1: (0, 17 * 16),
    3: (0, 18 * 16),
}

ENEMIES = {"Pooka": POOKA, "Fygar": FYGAR, "Rock": ROCK, "Pooka_Ghost": POOKA_GHOST}

STONE = (10 * 16, 0)
FALLOUT = {"c": (32, 96)}

CHAR_LENGTH = 16
CHAR_SIZE = CHAR_LENGTH, CHAR_LENGTH
SCALE = 1

COLORS = {
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "dark_red": (180, 0, 0),
    "pink": (255, 105, 180),
    "blue": (135, 206, 235),
    "orange": (255, 165, 0),
    "yellow": (255, 255, 0),
    "grey": (120, 120, 120),
}
BACKGROUND_COLOR = (0, 0, 0)
BACKGROUND_GROUND_LAYER = (222, 204, 166)
BACKGROUND_MIDDLE_LAYER = (148, 91, 20)
BACKGROUND_BOTTOM_LAYER = (112, 100, 84)
BACKGROUND_BED_LAYER = (56, 29, 10)


RANKS = {
    1: "1ST",
    2: "2ND",
    3: "3RD",
    4: "4TH",
    5: "5TH",
    6: "6TH",
    7: "7TH",
    8: "8TH",
    9: "9TH",
    10: "10TH",
}

SPRITES = None


async def messages_handler(ws_path, queue):
    async with websockets.connect(ws_path) as websocket:
        await websocket.send(json.dumps({"cmd": "join"}))

        while True:
            r = await websocket.recv()
            queue.put_nowait(r)

class Artifact(pygame.sprite.Sprite):
    def __init__(self, *args, **kw):
        self.x, self.y = None, None  # postpone to update_sprite()
        self.sprite_id = kw.pop("sprite_id", None)
        x, y = kw.pop("pos", ((kw.pop("x", 0), kw.pop("y", 0))))
        self.direction = "left"

        # 初期段階では仮の Surface を割り当てておくか,空にしておく
        self.image = pygame.Surface(CHAR_SIZE)
        self.rect = pygame.Rect(0, 0, CHAR_LENGTH, CHAR_LENGTH)
        super().__init__()

        # クラスが読み込まれた時点の初期化。SPRITESが無くてもエラーにしない
        if SPRITES:
            self.update_sprite((x, y))
        else:
            # まだ画像がない場合は座標の記録だけ行う
            self.x, self.y = scale((x, y))

    def update_sprite(self, pos=None):
        # 【超重要ガード】画像データ(SPRITES)のロードが完了していなければ、
        # fill も blit も一切行わずに安全に処理を抜ける(遅延初期化)
        if SPRITES is None:
            return

        if not pos:
            px, py = self.x, self.y
        else:
            px, py = scale(pos)

        self.rect = pygame.Rect(px, py, CHAR_LENGTH, CHAR_LENGTH)

        # 画像がロードされているこのタイミングで初めて Surface を安全に初期化
        self.image = pygame.Surface(CHAR_SIZE)
        self.image.fill((0, 0, 230))

        # スプライトデータの安全な割り当て
        if not hasattr(self, "sprite") or self.sprite is None:
            self.sprite = (SPRITES, (0, 0), (*STAR, *scale((1, 1))))
        else:
            # 既存のタプル(SPRITESがNoneだった古いデータ)を最新のSPRITESに差し替え
            self.sprite = (SPRITES, self.sprite[1], self.sprite[2])

        self.image.blit(*self.sprite)
        self.image.set_colorkey((108, 7, 0))
        self.x, self.y = px, py

    def update(self, *args, **kw):
        self.update_sprite()

class Rock(Artifact):
    def __init__(self, *args, **kw):
        # ガード処理: SPRITES がある場合のみタプルを設定する
        if SPRITES:
            self.sprite = (SPRITES, (0, 0), (*ROCK[0], *scale((1, 1))))
        else:
            self.sprite = None
        self.name = "rock"
        super().__init__(*args, **kw)

class Rope(Artifact):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)

    def update(self, *args, **kw):
        dir = kw.pop("dir")
        pos = kw.pop("pos")
        if kw.pop("sprite_id") != "rope":
            return

        if dir in [1, 3]:  # East or West
            column = len(pos)
            line = 1
        else:
            column = 1
            line = len(pos)

        self.image = pygame.Surface((column * CHAR_LENGTH, line * CHAR_LENGTH))
        self.image.set_colorkey((108, 7, 0))

        if dir in [0, 3]:
            px, py = scale(pos[-1])
        else:
            px, py = scale(pos[0])
        # Rect の格納はタプル結合ではなく直接数値を指定する
        self.rect = pygame.Rect(px, py, column * CHAR_LENGTH, line * CHAR_LENGTH)
        self.image.fill((0, 0, 230))

        for p in range(len(pos)):
            if dir in [1, 3]:
                sx, sy = scale((p, 0))
                self.image.blit(SPRITES, (sx, sy), (*ROPE_EDGE[dir], *scale((1, 1))))
            else:
                sx, sy = scale((0, p))
                self.image.blit(SPRITES, (sx, sy), (*ROPE_EDGE[dir], *scale((1, 1))))

class Fire(Artifact):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)

    def update(self, *args, **kw):
        dir = kw.pop("dir")
        pos = kw.pop("pos")

        if kw.pop("sprite_id") != self.sprite_id:
            return

        column = len(pos)
        line = 1

        self.image = pygame.Surface((column * CHAR_LENGTH, line * CHAR_LENGTH))

        if dir in [0, 3]:
            px, py = scale(pos[-1])
        else:
            px, py = scale(pos[0])
        # Rect の格納はタプル結合ではなく直接数値を指定する
        self.rect = pygame.Rect(px, py, column * CHAR_LENGTH, line * CHAR_LENGTH)
        self.image.fill((0, 0, 230))

        for p in range(len(pos)):
            sx, sy = scale((p, 0))
            self.image.blit(SPRITES, (sx, sy), (*FYGAR_FIRE[dir], *scale((1, 1))))

class DigDug(Artifact):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)

    def update(self, new_pos):
        x, y = scale(new_pos)

        if x > self.x:
            self.direction = "right"
        if x < self.x:
            self.direction = "left"
        if y > self.y:
            self.direction = "down"
        if y < self.y:
            self.direction = "up"

        self.sprite = (SPRITES, (0, 0), (*DIGDUG[self.direction], *scale((1, 1))))
        self.update_sprite(tuple(new_pos))


class Enemy(Artifact):
    def __init__(self, *args, **kw):
        self.name = kw.pop("name")
        super().__init__(*args, **kw)

    def update(self, pos, sprite_id, traverse=False):
        if sprite_id != self.sprite_id:
            return
        x, y = scale(pos)

        if x > self.x:
            self.direction = "right"
        if x < self.x:
            self.direction = "left"
        if y > self.y:
            self.direction = "down"
        if y < self.y:
            self.direction = "up"

        self.sprite = (
            SPRITES,
            (0, 0),
            (
                *ENEMIES[self.name + "_Ghost" if traverse else self.name][
                    self.direction
                ],
                *scale((1, 1)),
            ),
        )
        self.update_sprite(pos)


def clear_callback(surf, rect):
    """beneath everything there is a passage."""
    pygame.draw.rect(surf, BACKGROUND_COLOR, rect)


def scale(pos):
    x, y = pos
    return int(x * CHAR_LENGTH / SCALE), int(y * CHAR_LENGTH / SCALE)


def draw_background(mapa):
    background = pygame.Surface(scale((int(mapa.size[0]), int(mapa.size[1]))))
    for x in range(int(mapa.size[0])):
        for y in range(int(mapa.size[1])):
            wx, wy = scale((x, y))
            if mapa.map[x][y] == Tiles.STONE:
                if y < mapa.ver_tiles / 4:
                    pygame.draw.rect(
                        background, BACKGROUND_GROUND_LAYER, (wx, wy, *scale((1, 1)))
                    )
                elif y < mapa.ver_tiles / 2:
                    pygame.draw.rect(
                        background, BACKGROUND_MIDDLE_LAYER, (wx, wy, *scale((1, 1)))
                    )
                elif y < mapa.ver_tiles * 3 / 4:
                    pygame.draw.rect(
                        background, BACKGROUND_BOTTOM_LAYER, (wx, wy, *scale((1, 1)))
                    )
                else:
                    pygame.draw.rect(
                        background, BACKGROUND_BED_LAYER, (wx, wy, *scale((1, 1)))
                    )
            else:
                pygame.draw.rect(background, BACKGROUND_COLOR, (wx, wy, *scale((1, 1))))
    return background


def draw_info(SCREEN, text, pos, color=COLORS["dark_red"], background=None):
    myfont = pygame.font.Font(None, int(22 / SCALE))
    textsurface = myfont.render(text, True, color, background)

    x, y = pos
    if x > SCREEN.get_width():
        pos = SCREEN.get_width() - (textsurface.get_width() + 10), y
    if y > SCREEN.get_height():
        pos = x, SCREEN.get_height() - textsurface.get_height()

    if background:
        SCREEN.blit(background, pos)
    else:
        erase = pygame.Surface(textsurface.get_size())
        erase.fill(COLORS["grey"])

    SCREEN.blit(textsurface, pos)
    return textsurface.get_width(), textsurface.get_height()


async def main_loop(q):
    try:
        while True:
            await main_game(q)
    except asyncio.CancelledError:
        logger.info("Main loop has been canceled")


async def main_game(q):
    global SPRITES, SCREEN

    main_group = pygame.sprite.LayeredUpdates()
    weapons_group = pygame.sprite.RenderUpdates()
    enemies_group = pygame.sprite.RenderUpdates()

    logging.info("Waiting for map information from server")
    state = await q.get()  # first state message includes map information
    logging.debug("Initial game status: %s", state)
    newgame_json = json.loads(state)

    GAME_SPEED = newgame_json["fps"]
    mapa = Map(size=newgame_json["size"], mapa=newgame_json["map"])
    SCREEN = pygame.display.set_mode(scale(mapa.size))
    SPRITES = pygame.image.load("data/digdug.png").convert_alpha()

    BACKGROUND = draw_background(mapa)
    SCREEN.blit(BACKGROUND, (0, 0))
    main_group.add(DigDug(pos=mapa.digdug_spawn))

    # 初回の状態を代入
    state = {**newgame_json, "score": 0, "player": "player1", "digdug": mapa.digdug_spawn}

    while True:
        if "size" in state and "map" in state:
            # データの安全チェック: digdug の位置が None 又は入っていない場合は今回はスキップして次を待つ
            if state.get("digdug") is None:
                logger.warning("Flame initialization skipped by DigDug's position is None")
                try:
                    state = json.loads(q.get_nowait())
                except asyncio.QueueEmpty:
                    await asyncio.sleep(1 / GAME_SPEED)
                continue  # while loopの先頭に戻り次のデータを待つ
            # New level! lets clean everything up!
            logger.info("New level! %s", state["level"])
            # debug用:サーバから届いた生の値をログに出す
            logger.debug(f"DEBUG - size: {state.get('size')}, digdug: {state.get('digdug')}")

            try:
                mapa = Map(size=state["size"], mapa=state["map"])
                BACKGROUND = draw_background(mapa)
                SCREEN.blit(BACKGROUND, (0, 0))

                main_group.empty()
                enemies_group.empty()
                weapons_group.empty()

                # ここで spawning する座標が不正(例:[x, y] ではなく [[x, y]] 等)な可能性あり
                main_group.add(DigDug(pos=state["digdug"]))
                mapa.level = state["level"]
            except Exception as e:
                logger.error(f"level inititialization error: {e} | spawn位置: {getattr(mapa, 'digdug_spawn', 'None')}")
                raise e

            mapa = Map(size=state["size"], mapa=state["map"])
            BACKGROUND = draw_background(mapa)

            SCREEN.blit(BACKGROUND, (0, 0))

            main_group.empty()
            enemies_group.empty()
            weapons_group.empty()
            main_group.add(DigDug(pos=mapa.digdug_spawn))
            mapa.level = state["level"]

        if "digdug" in state and state["digdug"] is not None:
            dx, dy = scale(state["digdug"])
            dw, dh = scale((1, 1))
            # 安全に Rect を作成して穴掘りを描画
            pygame.draw.rect(BACKGROUND, (0, 0, 0), pygame.Rect(dx, dy, dw, dh))

        if "highscores" not in state:
            SCREEN.blit(BACKGROUND, (0, 0))

        def quit():
            # clean up and exit
            pygame.display.quit()
            pygame.quit()
            raise asyncio.CancelledError()
            sys.exit(0)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                quit()

        if pygame.key.get_pressed()[pygame.K_ESCAPE]:
            quit()

        main_group.clear(SCREEN, clear_callback)
        weapons_group.clear(SCREEN, clear_callback)
        enemies_group.clear(SCREEN, clear_callback)

        if "score" in state and "player" in state:
            text = str(state["score"])
            draw_info(SCREEN, text.zfill(6), (5, 1))
            text = str(state["player"]).rjust(32)
            draw_info(SCREEN, text, (4000, 1))

        if "lives" in state and "level" in state:
            w, h = draw_info(SCREEN, "lives: ", (SCREEN.get_width() / 4, 1))
            draw_info(
                SCREEN,
                f"{state['lives']}",
                (SCREEN.get_width() / 4 + w, 1),
                color=COLORS["red"],
            )
            w, h = draw_info(SCREEN, "level: ", (2 * SCREEN.get_width() / 4, 1))
            draw_info(
                SCREEN,
                f"{state['level']}",
                (2 * SCREEN.get_width() / 4 + w, 1),
                color=COLORS["red"],
            )

        if "step" in state:
            w, h = draw_info(SCREEN, "steps: ", (3 * SCREEN.get_width() / 4, 1))
            draw_info(
                SCREEN,
                f"{state['step']}",
                (3 * SCREEN.get_width() / 4 + w, 1),
                color=COLORS["red"],
            )

        if "digdug" in state:
            main_group.update(state["digdug"])

        if "rope" in state:
            if len(weapons_group) == 0:
                weapons_group.add(Rope())
            weapons_group.update(
                sprite_id="rope", dir=state["rope"]["dir"], pos=state["rope"]["pos"]
            )
        else:
            weapons_group.empty()

        if "enemies" in state:
            enemies_alive = []
            for enemy in state["enemies"]:
                enemies_alive.append(enemy["id"])

                if enemy["id"] not in [e.sprite_id for e in enemies_group]:
                    enemies_group.add(
                        Enemy(
                            name=enemy["name"], pos=enemy["pos"], sprite_id=enemy["id"]
                        )
                    )
                else:
                    enemies_group.update(
                        sprite_id=enemy["id"],
                        pos=enemy["pos"],
                        traverse="traverse" in enemy,
                    )

                if "fire" in enemy:
                    if enemy["id"] not in [w.sprite_id for w in weapons_group]:
                        weapons_group.add(Fire(sprite_id=enemy["id"]))
                    weapons_group.update(
                        sprite_id=enemy["id"], dir=enemy["dir"], pos=enemy["fire"]
                    )
                elif enemy["id"] in [w.sprite_id for w in weapons_group]:
                    weapons_group.remove(
                        [w for w in weapons_group if w.sprite_id == enemy["id"]][0]
                    )

            for e in enemies_group:  # remove dead enemies
                if e.sprite_id not in enemies_alive:
                    enemies_group.remove(e)

        if "rocks" in state:
            for rock in state["rocks"]:
                enemies_group.add(Rock(pos=rock["pos"], sprite_id=rock["id"]))

        main_group.draw(SCREEN)
        enemies_group.draw(SCREEN)
        weapons_group.draw(SCREEN)

        if "highscores" in state:
            highscores = state["highscores"]
            if (f"<{state['player']}>", state["score"]) not in highscores:
                highscores.append((f"<{state['player']}>", state["score"]))
            highscores = sorted(highscores, key=lambda s: s[1], reverse=True)[:-1]
            highscores = highscores[: len(RANKS)]

            HIGHSCORES = pygame.Surface(scale((20, 16)))
            HIGHSCORES.fill(COLORS["grey"])

            draw_info(HIGHSCORES, "THE 10 BEST PLAYERS", scale((5, 1)), COLORS["white"])
            draw_info(HIGHSCORES, "RANK", scale((2, 3)), COLORS["orange"])
            draw_info(HIGHSCORES, "SCORE", scale((6, 3)), COLORS["orange"])
            draw_info(HIGHSCORES, "NAME", scale((11, 3)), COLORS["orange"])

            for i, highscore in enumerate(highscores):
                c = (i % 5) + 1
                draw_info(
                    HIGHSCORES,
                    RANKS[i + 1],
                    scale((2, i + 5)),
                    list(COLORS.values())[c],
                )
                draw_info(
                    HIGHSCORES,
                    str(highscore[1]),
                    scale((6, i + 5)),
                    list(COLORS.values())[c],
                )
                draw_info(
                    HIGHSCORES,
                    highscore[0],
                    scale((11, i + 5)),
                    list(COLORS.values())[c],
                )

            SCREEN.blit(
                HIGHSCORES,
                (
                    (SCREEN.get_width() - HIGHSCORES.get_width()) / 2,
                    (SCREEN.get_height() - HIGHSCORES.get_height()) / 2,
                ),
            )
            pygame.display.flip()  # Show highscores and wait for a new game
            break

        pygame.display.flip()

        try:
            state = json.loads(q.get_nowait())
        except asyncio.QueueEmpty:
        # Queue が空の時は 1/FPS 秒待機してループを譲る(CPU使用率100%化を防止)
            await asyncio.sleep(1.0 / GAME_SPEED)
            continue

# Entry point
async def connect(ws_path, queue):
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(messages_handler(ws_path, queue))
            tg.create_task(main_loop(queue))
    except* Exception as eg:
        for e in eg.exceptions:
            logger.error(f"Task error: {e}")

if __name__ == "__main__":
    SERVER = os.environ.get("SERVER", "localhost")
    PORT = os.environ.get("PORT", "8000")

    parser = argparse.ArgumentParser()
    parser.add_argument("--server", help="IP address of the server", default=SERVER)
    parser.add_argument(
        "--scale", help="reduce size of window by x times", type=int, default=1
    )
    parser.add_argument("--port", help="TCP port", type=int, default=PORT)
    args = parser.parse_args()
    SCALE = args.scale

    pygame.font.init()
    q = asyncio.Queue()

    ws_path = f"ws://{args.server}:{args.port}/viewer"

    try:
        asyncio.run(connect(ws_path, q))
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Closed by Player")