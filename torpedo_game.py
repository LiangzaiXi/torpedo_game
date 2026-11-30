from __future__ import annotations
import argparse
from collections import Counter, deque
from dataclasses import dataclass, field
import random
import time

SIZE = 9
RADAR_LIFETIME = 2
SHIPS_PER_FLEET = 3
DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))
NEIGHBORS = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]


def in_bounds(p, size=SIZE):
    return 0 <= p[0] < size and 0 <= p[1] < size


def cells_in_rect(center, width, height):
    x, y = center
    return [
        (x + dx, y + dy)
        for dy in range(-(height // 2), height - height // 2)
        for dx in range(-(width // 2), width - width // 2)
    ]


@dataclass
class Ship:
    name: str = "艦艇"
    symbol: str = "S"
    width: int = 1
    height: int = 2
    weapons: tuple[str, ...] = ("torpedo",)
    positions: set[tuple[int, int]] = field(default_factory=set)
    hits: set[tuple[int, int]] = field(default_factory=set)

    def is_sunk(self):
        return bool(self.positions) and self.positions <= self.hits

    def is_alive(self):
        return bool(self.positions) and not self.is_sunk()

    def place(self, x, y, rotated=False):
        w, h = (self.height, self.width) if rotated else (self.width, self.height)
        return {(x + dx, y + dy) for dy in range(h) for dx in range(w)}


class AttackSubmarine(Ship):
    def __init__(self):
        super().__init__("攻撃型潜水艦", "A", 1, 2, ("torpedo", "cross"))


class StandardSubmarine(Ship):
    def __init__(self):
        super().__init__("通常型潜水艦", "S", 1, 3, ("torpedo", "double"))


class NuclearSubmarine(Ship):
    def __init__(self):
        super().__init__("原子力潜水艦", "N", 1, 4, ("torpedo",))


class Carrier(Ship):
    def __init__(self):
        super().__init__("空母", "C", 2, 4, ("radar",))


class Scout(Ship):
    def __init__(self):
        super().__init__(
            "偵察機", "P", 1, 1, ("radar", "wide_radar", "directional_radar")
        )


class Destroyer(Ship):
    def __init__(self):
        super().__init__("駆逐艦", "D", 1, 3, ("torpedo", "cross", "depth_charge"))


SHIP_TYPES = {
    "1": AttackSubmarine,
    "2": StandardSubmarine,
    "3": NuclearSubmarine,
    "4": Carrier,
    "5": Scout,
    "6": Destroyer,
}


class Weapon:
    key = ""
    name = ""
    limit = None
    kind = "attack"

    def targets(self, center):
        return [center]

    def scan_cells(self, center, direction=None):
        return []


class Torpedo(Weapon):
    key, name, limit = "torpedo", "通常魚雷", None


class DoubleTorpedo(Weapon):
    key, name, limit = "double", "二連装魚雷", 3

    def targets(self, center):
        return [center]


class CrossTorpedo(Weapon):
    key, name, limit = "cross", "十字魚雷", 2

    def targets(self, center):
        x, y = center
        return [center] + [(x + dx, y + dy) for dx, dy in DIRECTIONS]


class DepthCharge(Weapon):
    key, name, limit = "depth_charge", "爆雷(3x3)", 1

    def targets(self, center):
        return cells_in_rect(center, 3, 3)


class BasicRadar(Weapon):
    key, name, limit, kind = "radar", "通常レーダー(3x3)", None, "scan"

    def scan_cells(self, center, direction=None):
        return cells_in_rect(center, 3, 3)


class WideRadar(Weapon):
    key, name, limit, kind = "wide_radar", "広域レーダー(5x5)", 1, "scan"

    def scan_cells(self, center, direction=None):
        return cells_in_rect(center, 5, 5)


class DirectionalRadar(Weapon):
    key, name, limit, kind = "directional_radar", "方向レーダー(直線5)", 2, "scan"

    def scan_cells(self, center, direction=None):
        dx, dy = direction or (0, -1)
        return [(center[0] + n * dx, center[1] + n * dy) for n in range(5)]


WEAPONS = {
    w.key: w()
    for w in (
        Torpedo,
        DoubleTorpedo,
        CrossTorpedo,
        DepthCharge,
        BasicRadar,
        WideRadar,
        DirectionalRadar,
    )
}


@dataclass
class RadarContact:
    detected: bool
    remaining: int = RADAR_LIFETIME


class Fleet:
    def __init__(self, ships, size=SIZE):
        self.ships = ships
        self.size = size
        self.ammo = {k: w.limit for k, w in WEAPONS.items()}
        self.radar_logs = []
        self.radar_contacts: dict[tuple[int, int], RadarContact] = {}
        self.radar_last_scan = None

    def advance_radar_time(self):
        expired = []
        for p, contact in self.radar_contacts.items():
            contact.remaining -= 1
            if contact.remaining <= 0:
                expired.append(p)
        for p in expired:
            del self.radar_contacts[p]
        if not self.radar_contacts:
            self.radar_last_scan = None

    def record_radar_scan(self, cells, occupied, name):
        self.advance_radar_time()
        count = 0
        for p in cells:
            detected = p in occupied
            count += detected
            self.radar_contacts[p] = RadarContact(detected)
        self.radar_last_scan = (name, count)
        return count

    def occupied(self):
        return {p for ship in self.ships for p in ship.positions}

    def can_place(self, ship, positions):
        return all(in_bounds(p, self.size) for p in positions) and not (
            positions & self.occupied()
        )

    def place(self, ship, x, y, rotate=False):
        positions = ship.place(x, y, rotate)
        if not self.can_place(ship, positions):
            return False
        ship.positions = positions
        return True

    def random_place_all(self, rng):
        for ship in self.ships:
            for _ in range(1000):
                if self.place(
                    ship,
                    rng.randrange(self.size),
                    rng.randrange(self.size),
                    rng.choice((True, False)),
                ):
                    break
            else:
                raise RuntimeError(
                    "艦隊を配置できません。艦数や盤面を確認してください。"
                )

    def attack(self, p):
        for ship in self.ships:
            if p in ship.positions:
                if p in ship.hits:
                    return "repeat", None
                ship.hits.add(p)
                return ("sunk" if ship.is_sunk() else "hit"), (
                    ship if ship.is_sunk() else None
                )
        near = any((p[0] + dx, p[1] + dy) in self.occupied() for dx, dy in NEIGHBORS)
        return ("near" if near else "miss"), None

    def has_offense(self):
        return any(
            s.is_alive() and any(WEAPONS[k].kind == "attack" for k in s.weapons)
            for s in self.ships
        )

    def available(self):
        keys = set()
        for ship in self.ships:
            if ship.is_alive():
                keys.update(ship.weapons)
        return [
            key
            for key in WEAPONS
            if key in keys and (self.ammo[key] is None or self.ammo[key] > 0)
        ]

    def use_ammo(self, key):
        if key not in self.available():
            return False
        if self.ammo[key] is not None:
            self.ammo[key] -= 1
        return True

    def defeated(self):
        return all(s.is_sunk() for s in self.ships) or not self.has_offense()

    def summary(self):
        counts = Counter(s.name for s in self.ships)
        sunk = Counter(s.name for s in self.ships if s.is_sunk())
        return " / ".join(
            f"{name} {n}隻 (撃沈{sunk[name]})" for name, n in counts.items()
        )


class CPU:
    def __init__(self, rng, size=SIZE, hard=False):
        self.rng, self.size, self.hard = rng, size, hard
        self.tried = set()
        self.priority = deque()
        self.hit_history = []

    def choose_target(self):
        while self.priority:
            p = self.priority.popleft()
            if p not in self.tried and in_bounds(p, self.size):
                self.tried.add(p)
                return p
        remaining = [
            (x, y)
            for y in range(self.size)
            for x in range(self.size)
            if (x, y) not in self.tried
        ]
        if self.hard:
            checker = [p for p in remaining if (p[0] + p[1]) % 2 == 0]
            if checker:
                remaining = checker
        if not remaining:
            return None
        p = self.rng.choice(remaining)
        self.tried.add(p)
        return p

    def feedback(self, p, result):
        if result == "sunk":
            self.hit_history.clear()
            self.priority.clear()
            return
        if result == "hit":
            self.hit_history.append(p)
            if self.hard and len(self.hit_history) >= 2:
                prev = self.hit_history[-2]
                dx, dy = p[0] - prev[0], p[1] - prev[1]
                if (dx, dy) in DIRECTIONS:
                    line_targets = [
                        (p[0] + dx, p[1] + dy),
                        (prev[0] - dx, prev[1] - dy),
                    ]
                    for t in line_targets:
                        if in_bounds(t, self.size) and t not in self.tried:
                            self.priority.appendleft(t)
                    return
            offsets = DIRECTIONS if self.hard else NEIGHBORS
            candidates = [(p[0] + dx, p[1] + dy) for dx, dy in offsets]
            self.rng.shuffle(candidates)
            if self.hard:
                self.priority.extendleft(candidates)
            else:
                self.priority.extend(candidates)
        elif result == "near":
            candidates = [(p[0] + dx, p[1] + dy) for dx, dy in NEIGHBORS]
            self.rng.shuffle(candidates)
            self.priority.extend(candidates)


DEPARTURE = r"""
                      |\
                 _____|_\________
         _______/_______________  \____
    ____/  _  _   _   _  _     \______\____
   /_________________________________________\
   \_________________________________________/
 ~~~~~~\_________________________________/~~~~~~~~
 ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
                  FLEET DEPARTURE
"""
SINKING = r"""
                 |\       *
         ________|_\___  ***
     ___/______________\_***___
  ~~~\____________________/~~~~~~~~~~~~~~~~
  ~~~~~\______________/~~~~~~~~~~~~~~~~~~~~
  ~~~~~~~~~~~\____/~~~~~~~~~~~~~~~~~~~~~~~~
                 ENEMY SUNK!
"""


def animation(ascii_art, enabled=True):
    if enabled:
        print("\n" + ascii_art)
        time.sleep(0.45)


def parse_coord(raw, size=SIZE):
    s = raw.strip().replace(",", " ").split()
    if len(s) != 2:
        return None
    try:
        x, y = map(int, s)
    except ValueError:
        return None
    p = (x - 1, y - 1)
    return p if in_bounds(p, size) else None


def ask_coord(prompt, size=SIZE, allow_cancel=False):
    while True:
        s = input(prompt).strip().lower()
        if s == "q":
            raise KeyboardInterrupt
        if allow_cancel and s == "b":
            return None
        p = parse_coord(s, size)
        if p is not None:
            return p
        cancel_msg = "bで戻る / " if allow_cancel else ""
        print(
            f"座標は「列 行」で入力してください（例: 3 5、1〜{size}）。{cancel_msg}qで終了。"
        )


def board_lines(fleet, shots=None, own=False, radar_contacts=None):
    shots = shots or {}
    occupied = {p: ship.symbol for ship in fleet.ships for p in ship.positions}
    radar_contacts = radar_contacts or {}
    rows = ["    " + " ".join(str(i + 1) for i in range(fleet.size))]
    for y in range(fleet.size):
        tiles = []
        for x in range(fleet.size):
            p = x, y
            if p in shots:
                tiles.append(
                    {"hit": "X", "sunk": "X", "miss": "o", "near": "?", "repeat": "X"}[
                        shots[p]
                    ]
                )
            elif own and p in occupied:
                tiles.append(occupied[p])
            elif p in radar_contacts:
                tiles.append("^" if radar_contacts[p].detected else "-")
            else:
                tiles.append(".")
        rows.append(f"{y + 1:>2}  " + " ".join(tiles))
    return rows


def show_boards(player, enemy, player_shots, cpu_shots, turn, reveal_enemy=False):
    left = board_lines(
        enemy, player_shots, own=reveal_enemy, radar_contacts=player.radar_contacts
    )
    right = board_lines(player, cpu_shots, own=True)
    print(f"\n========== TURN {turn} / 魚雷ゲーム ==========")
    print("敵艦隊: " + enemy.summary())
    print("自艦隊: " + player.summary())
    print(
        "     敵の海域（"
        + ("DEBUG: 艦影公開" if reveal_enemy else "配置は秘密")
        + "）         自艦隊（被弾状況）"
    )
    for a, b in zip(left, right):
        print(f"{a:<26} {b}")
    print("表示: X 命中  o 外れ  ? 至近弾  ^ 艦影反応  - 反応なし  . 未調査")
    if player.radar_contacts:
        contact_counts = Counter(c.remaining for c in player.radar_contacts.values())
        time_info = " / ".join(
            f"残り{n}行動:{count}マス" for n, count in sorted(contact_counts.items())
        )
        print(f"レーダー情報（探知位置を一時表示）: {time_info}")
        if player.radar_last_scan:
            name, count = player.radar_last_scan
            print(f"直近の索敵: {name} / 艦影反応 {count}マス")
    print(
        "兵装: "
        + " / ".join(
            f'{WEAPONS[k].name}[{"∞" if player.ammo[k] is None else player.ammo[k]}]'
            for k in player.available()
        )
    )


def choose_fleet(size=SIZE):
    print("\n--- 艦隊編成 ---")
    print(f"艦種は全6種類。{size}×{size}の海域に2〜3隻を選択できます。")
    print("同じ艦種を複数選んでもOKです（例: 2 2 6）。")
    for k, ctor in SHIP_TYPES.items():
        s = ctor()
        print(
            f' {k}: {s.name} ({s.width}x{s.height}) | {", ".join(WEAPONS[w].name for w in s.weapons)}'
        )
    print("※空母・偵察機は攻撃能力なし。通常レーダーは両艦とも無制限です。")
    print("※支援艦だけの編成も選択できますが、攻撃不能のため戦闘開始時に敗北します。")
    while True:
        s = input("6種類から2〜3隻の番号を空白区切りで入力 (例: 1 4 6): ").strip()
        if s.lower() == "q":
            raise KeyboardInterrupt
        values = s.split()
        if 2 <= len(values) <= SHIPS_PER_FLEET and all(v in SHIP_TYPES for v in values):
            ships = [SHIP_TYPES[v]() for v in values]
            if try_place_all(Fleet(ships, size), random.Random(0)):
                return [SHIP_TYPES[v]() for v in values]
            print(
                f"この艦隊は{size}×{size}の海域に配置できません。別の編成を選んでください。"
            )
            continue
        print("番号1〜6の中から、2〜3隻を選んでください。")


def try_place_all(fleet, rng):
    if sum(ship.width * ship.height for ship in fleet.ships) > fleet.size**2:
        return False
    ships = sorted(fleet.ships, key=lambda ship: ship.width * ship.height, reverse=True)
    occupied = set()

    def place_next(index):
        if index == len(ships):
            return True
        ship = ships[index]
        candidates = []
        for rotated in (False, True):
            for y in range(fleet.size):
                for x in range(fleet.size):
                    cells = ship.place(x, y, rotated)
                    if all(in_bounds(p, fleet.size) for p in cells) and not (
                        cells & occupied
                    ):
                        if cells not in candidates:
                            candidates.append(cells)
        rng.shuffle(candidates)
        for cells in candidates:
            ship.positions = cells
            occupied.update(cells)
            if place_next(index + 1):
                return True
            occupied.difference_update(cells)
            ship.positions = set()
        return False

    if place_next(0):
        return True
    for ship in fleet.ships:
        ship.positions.clear()
    return False


def place_player_fleet(fleet, rng):
    s = input("配置方法 [a: 自動 / m: 手動] (Enterで自動): ").strip().lower()
    if s != "m":
        if not try_place_all(fleet, rng):
            raise RuntimeError("艦船を配置できません。編成を変更してください。")
        return
    for ship in fleet.ships:
        while True:
            print("\n".join(board_lines(fleet, own=True)))
            print(f"{ship.name} ({ship.width}x{ship.height}) を配置")
            p = ask_coord("左上の座標「列 行」: ", fleet.size)
            rotate = input("90度回転しますか？ [y/N] ").strip().lower() == "y"
            if fleet.place(ship, *p, rotate):
                break
            print("そこには配置できません（盤外または艦船が重複）。")


def offer_weapon(fleet):
    keys = fleet.available()
    print(
        "\n兵装選択: "
        + " / ".join(f"{i + 1}:{WEAPONS[k].name}" for i, k in enumerate(keys))
    )
    while True:
        s = input("番号を入力（q終了）: ").strip().lower()
        if s == "q":
            raise KeyboardInterrupt
        if s.isdigit() and 1 <= int(s) <= len(keys):
            return keys[int(s) - 1]
        print("表示された番号を選んでください。")


def perform_player_action(key, player, enemy, results, animations):
    weapon = WEAPONS[key]
    center = ask_coord(
        "目標座標「列 行」（bで兵装選択に戻る）: ", enemy.size, allow_cancel=True
    )
    if center is None:
        print("兵装選択に戻ります。")
        return False
    direction = None
    if key == "directional_radar":
        while True:
            d = input("探索方向 [w上/a左/s下/d右/b戻る]: ").strip().lower()
            if d == "b":
                print("兵装選択に戻ります。")
                return False
            if d in {"w": (0, -1), "a": (-1, 0), "s": (0, 1), "d": (1, 0)}:
                direction = {"w": (0, -1), "a": (-1, 0), "s": (0, 1), "d": (1, 0)}[d]
                break
            print("w/a/s/d または b を入力してください。")
    extra = None
    if key == "double":
        extra = ask_coord(
            "2発目の目標座標「列 行」（bで兵装選択に戻る）: ",
            enemy.size,
            allow_cancel=True,
        )
        if extra is None:
            print("兵装選択に戻ります。")
            return False
    targets = (
        [p for p in weapon.scan_cells(center, direction) if in_bounds(p, enemy.size)]
        if weapon.kind == "scan"
        else [
            p
            for p in weapon.targets(center) + ([extra] if extra else [])
            if in_bounds(p, enemy.size)
        ]
    )
    targets = list(dict.fromkeys(targets))
    if weapon.kind == "attack" and all(p in results for p in targets):
        print("その範囲はすでに攻撃済み。弾薬を消費せず選び直せます。")
        return False
    if not player.use_ammo(key):
        print("この兵装は使用できません。")
        return False
    if weapon.kind == "scan":
        count = player.record_radar_scan(targets, enemy.occupied(), weapon.name)
        print(f"索敵結果: {len(targets)}マスを調査。艦影反応 {count} マス。")
        player.radar_logs.append((key, center, count))
        print(
            f"艦影あり ^ / 反応なし - を表示（探索後の{RADAR_LIFETIME}行動まで有効）。"
        )
        return True
    player.advance_radar_time()
    for p in targets:
        label = f"({p[0] + 1},{p[1] + 1})"
        if p in results:
            print(f"{label}: 攻撃済みのためスキップ")
            continue
        outcome, sunk = enemy.attack(p)
        results[p] = outcome
        print(
            f"{label}: "
            + {"hit": "命中！", "sunk": "撃沈！", "miss": "外れ", "near": "至近弾！"}[
                outcome
            ]
        )
        if sunk:
            print("撃沈艦:", sunk.name)
            animation(SINKING, animations)
    return True


def cpu_turn(cpu, player, shots, animations):
    p = cpu.choose_target()
    if p is None:
        return
    outcome, sunk = player.attack(p)
    shots[p] = outcome
    cpu.feedback(p, outcome)
    print(
        f"敵の攻撃 ({p[0] + 1},{p[1] + 1}): "
        + {"hit": "命中！", "sunk": "撃沈！", "miss": "外れ", "near": "至近弾！"}[
            outcome
        ]
    )
    if sunk:
        print("こちらの", sunk.name, "が撃沈されました！")
        animation(SINKING, animations)


def make_debug_enemy_fleet(size):
    if size == 4:
        ships = [AttackSubmarine(), StandardSubmarine(), Scout()]
        placements = [(0, 0), (2, 1), (3, 0)]
    elif size == 5:
        ships = [AttackSubmarine(), StandardSubmarine(), NuclearSubmarine()]
        placements = [(0, 0), (2, 1), (4, 0)]
    elif size == 6:
        ships = [AttackSubmarine(), StandardSubmarine(), Carrier()]
        placements = [(0, 0), (2, 1), (4, 0)]
    else:
        raise ValueError("デバッグ海域は4×4、5×5、6×6から選択します。")
    fleet = Fleet(ships, size)
    for ship, (x, y) in zip(ships, placements):
        if not fleet.place(ship, x, y):
            raise AssertionError("デバッグ用の固定配置が不正です")
    return fleet


def make_cpu_fleet(rng, size=SIZE):
    pool = [
        AttackSubmarine,
        StandardSubmarine,
        NuclearSubmarine,
        Destroyer,
        Carrier,
        Scout,
    ]
    classes = [rng.choice(pool[:4]), rng.choice(pool), rng.choice(pool)]
    fleet = Fleet([c() for c in classes], size)
    fleet.random_place_all(rng)
    return fleet


def run_tutorial(rng, animations=True):
    print("\n========== 初心者向けチュートリアル ==========")
    print("ゲームの基本（艦隊編成・レーダー・攻撃）を4×4の練習海域で体験します。")
    print("\n【ステップ1：艦隊編成の練習】")
    print(
        "通常は2〜3隻を選びます。攻撃艦とレーダー艦を組み合わせるのがおすすめです（例: 1 5）。"
    )
    ships = choose_fleet(4)
    player = Fleet(ships, 4)
    has_scan = any(WEAPONS[k].kind == "scan" for k in player.available())
    if not player.has_offense() or not has_scan:
        print(
            "※攻撃とレーダーの両方を練習するため、練習用の標準艦隊（攻撃型潜水艦＋偵察機）を使用します。"
        )
        player = Fleet([AttackSubmarine(), Scout()], 4)
    try_place_all(player, rng)
    enemy = Fleet([AttackSubmarine()], 4)
    enemy.place(enemy.ships[0], 1, 1, False)
    player_shots, cpu_shots = {}, {}
    print("\n【ステップ2：レーダー索敵の練習】")
    print(
        "レーダー系の兵装を選び、座標「2 2」付近を索敵してみましょう（^ が敵艦の反応です）。"
    )
    show_boards(player, enemy, player_shots, cpu_shots, 1, reveal_enemy=False)
    while True:
        key = offer_weapon(player)
        if WEAPONS[key].kind != "scan":
            print("ここではレーダー系の兵装を選んでください。")
            continue
        if perform_player_action(key, player, enemy, player_shots, animations):
            break
    print("\n【ステップ3：攻撃の練習】")
    print("レーダーの反応（^）を参考に、魚雷などの攻撃兵装で敵艦を撃沈してみましょう。")
    turn = 2
    while not enemy.defeated():
        show_boards(player, enemy, player_shots, cpu_shots, turn, reveal_enemy=False)
        key = offer_weapon(player)
        if WEAPONS[key].kind != "attack":
            print("ここでは攻撃系の兵装を選んでください。")
            continue
        if perform_player_action(key, player, enemy, player_shots, animations):
            turn += 1
    print("\nチュートリアル完了！本番のゲームに進みます。")
    input("Enterで本番の設定へ...")


def run_game(rng, animations=True, auto_demo=False, debug_size=None, hard_cpu=False):
    if auto_demo:
        player = Fleet([AttackSubmarine(), StandardSubmarine(), Destroyer()])
        player.random_place_all(rng)
    else:
        print("\n========== FLEET COMMAND / 魚雷ゲーム ==========")
        if (
            not debug_size
            and input("初心者向けチュートリアルを行いますか？ [y/N]: ").strip().lower()
            == "y"
        ):
            run_tutorial(rng, animations)
        size = debug_size or SIZE
        if debug_size:
            print(f"【DEBUG {size}×{size}】敵の艦影を公開／固定配置／敵の反撃なし。")
            print("命中やレーダーの検証用です。通常モードとはルールが異なります。")
        else:
            mode_input = (
                input("CPU難易度 [n: 通常 / h: 難しい] (Enterで通常): ").strip().lower()
            )
            if mode_input == "h":
                hard_cpu = True
            print(
                f'6種類の艦種から2〜3隻を選んで9x9の海域に配置（CPU: {"難しい" if hard_cpu else "通常"}）。'
            )
        print("命中X / 外れo / 至近弾? （周囲8マス以内に艦影あり）")
        player = Fleet(choose_fleet(size), size)
        place_player_fleet(player, rng)
    enemy = make_debug_enemy_fleet(debug_size) if debug_size else make_cpu_fleet(rng)
    animation(DEPARTURE, animations)
    player_shots, cpu_shots = {}, {}
    cpu = CPU(rng, player.size, hard=hard_cpu)
    turn = 0
    if not player.has_offense():
        print("この艦隊には攻撃手段がありません。出撃しましたが戦闘不能で敗北です。")
        return "lose"
    while True:
        turn += 1
        if auto_demo and turn > player.size * player.size * 3 + 10:
            raise RuntimeError("終了できないゲーム状態を検出しました")
        if not auto_demo:
            show_boards(
                player,
                enemy,
                player_shots,
                cpu_shots,
                turn,
                reveal_enemy=bool(debug_size),
            )
        action_finished = False
        while not action_finished:
            if auto_demo:
                keys = [k for k in player.available() if WEAPONS[k].kind == "attack"]
                key = "torpedo" if "torpedo" in keys else (keys[0] if keys else None)
                if key is None:
                    break
                pool = [
                    (x, y)
                    for y in range(enemy.size)
                    for x in range(enemy.size)
                    if (x, y) not in player_shots
                ]
                if not pool:
                    break
                center = rng.choice(pool)
                outcome, sunk = enemy.attack(center)
                player_shots[center] = outcome
                if sunk and animations:
                    animation(SINKING, True)
                action_finished = True
            else:
                key = offer_weapon(player)
                action_finished = perform_player_action(
                    key, player, enemy, player_shots, animations
                )
        if enemy.defeated():
            print("\n*** VICTORY! 敵艦隊を制圧しました！ ***")
            return "win"
        if player.defeated():
            print("\n*** DEFEAT! 自艦隊は戦闘不能です。 ***")
            return "lose"
        if debug_size:
            print("【DEBUG】敵の反撃はスキップ。次の検証へ進みます。")
            continue
        if not auto_demo:
            input("Enterで敵の反撃へ進む...")
        cpu_turn(cpu, player, cpu_shots, animations and not auto_demo)
        if player.defeated():
            print("\n*** DEFEAT! 自艦隊は戦闘不能です。 ***")
            return "lose"


def main():
    parser = argparse.ArgumentParser(description="ASCII魚雷ゲーム (艦隊編成＋CPU戦)")
    parser.add_argument(
        "--seed", type=int, default=None, help="乱数シード（動作確認用）"
    )
    parser.add_argument(
        "--no-animations", action="store_true", help="演出の待ち時間を省く"
    )
    parser.add_argument("--demo", action="store_true", help="自動対戦で動作確認する")
    parser.add_argument("--hard", action="store_true", help="CPUをハードモードにする")
    parser.add_argument(
        "--debug",
        type=int,
        choices=(4, 5, 6),
        metavar="{4,5,6}",
        help="検証モード: 小さな海域・敵の固定配置を公開・敵の反撃なし",
    )
    args = parser.parse_args()
    if args.debug and args.demo:
        parser.error("--debug と --demo は同時に指定できません")
    rng = random.Random(args.seed)
    try:
        while True:
            outcome = run_game(
                rng,
                animations=not args.no_animations and not args.demo,
                auto_demo=args.demo,
                debug_size=args.debug,
                hard_cpu=args.hard,
            )
            if args.demo:
                print("DEMO RESULT:", outcome)
                break
            if input("\nもう一度遊びますか？ [y/N] ").strip().lower() != "y":
                break
    except (KeyboardInterrupt, EOFError):
        print("\nゲームを終了しました。")


if __name__ == "__main__":
    main()
