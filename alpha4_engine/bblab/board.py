from dataclasses import dataclass, field
from math import dist, ceil
from collections import deque
from .model import Point

THRESHOLDS = {'Fragile': 5, 'Light': 10, 'Standard': 20, 'Reinforced': 30, 'Fortified': 50}


def distance(a, b):
    return dist(a, b)


def tile(x, y):
    return (int((x + 2.5) // 5) * 5, int((y + 2.5) // 5) * 5)


@dataclass
class Terrain:
    id: str
    cells: frozenset[tuple[int, int]]
    threshold: int | None
    cover: int = 2
    blocks_sight: bool = False
    blocks_move: bool = False
    physical: bool = True
    base_z: int = 0
    height: int = 5
    damaged_cover: int | None = None
    damaged_blocks_sight: bool | None = None
    damaged_blocks_move: bool | None = None
    state: int = 0

    @property
    def protection(self):
        return 0 if self.state == 2 else self.cover if self.state == 0 else (self.damaged_cover if self.damaged_cover is not None else max(0, self.cover - 2))

    @property
    def opaque(self):
        return self.state != 2 and (self.blocks_sight if self.state == 0 or self.damaged_blocks_sight is None else self.damaged_blocks_sight)

    @property
    def solid(self):
        return self.state != 2 and (self.blocks_move if self.state == 0 or self.damaged_blocks_move is None else self.damaged_blocks_move)

    def damage(self, amount, *, explosive=False, already_doubled=False, multiplier=1, flat=0):
        if self.threshold is None or self.state == 2:
            return 0
        total = amount * multiplier * (2 if explosive and self.physical and not already_doubled else 1) + flat
        before = self.state
        self.state = min(2, self.state + min(2, total // self.threshold))
        return self.state - before


@dataclass
class Board:
    width: int
    height: int
    terrain: list[Terrain] = field(default_factory=list)
    elevations: dict[tuple[int, int], int] = field(default_factory=dict)
    rough: set[tuple[int, int]] = field(default_factory=set)

    # Spatial index & geometry caches (automatically invalidated whenever terrain list/states change).
    _cache_sig: tuple | None = field(default=None, init=False, repr=False, compare=False)
    _cell_map: dict = field(default_factory=dict, init=False, repr=False, compare=False)
    _crossed_cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)
    _vis_cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)
    _cover_obj_cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)
    _cover_cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)
    _pass_cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def _sync_terrain(self):
        terrain = self.terrain
        sig = (len(terrain), tuple((id(t), t.state) for t in terrain))
        if sig != self._cache_sig:
            self._cache_sig = sig
            cell_map: dict[tuple[int, int], list[Terrain]] = {}
            for t in terrain:
                if t.state != 2:
                    for c in t.cells:
                        bucket = cell_map.get(c)
                        if bucket is None:
                            cell_map[c] = [t]
                        else:
                            bucket.append(t)
            self._cell_map = cell_map
            self._crossed_cache.clear()
            self._vis_cache.clear()
            self._cover_obj_cache.clear()
            self._cover_cache.clear()
            self._pass_cache.clear()

    # 5ft center-point abstraction; not a full creature-volume or corner visibility model.
    def ground(self, x, y):
        return self.elevations.get((x, y), 0)

    def point(self, x, y):
        return (x, y, self.ground(x, y))

    def ray(self, a, b):
        ax, ay, az = a
        dx = b[0] - ax
        dy = b[1] - ay
        dz = b[2] - az
        n = max(1, ceil(dist(a, b) / 1.25))
        inv = 1.0 / n
        ax_ = ax + 2.5
        ay_ = ay + 2.5
        az_ = az + 2.5
        return [
            ((int((ax_ + dx * (i * inv)) // 5) * 5, int((ay_ + dy * (i * inv)) // 5) * 5), az_ + dz * (i * inv))
            for i in range(1, n + 1)
        ]

    def crossed(self, a, b):
        self._sync_terrain()
        cell_map = self._cell_map
        if not cell_map:
            return []
        key = (a, b)
        cached = self._crossed_cache.get(key)
        if cached is not None:
            return cached
        ax, ay, az = a
        dx = b[0] - ax
        dy = b[1] - ay
        dz = b[2] - az
        n = max(1, ceil(dist(a, b) / 1.25))
        inv = 1.0 / n
        ax_ = ax + 2.5
        ay_ = ay + 2.5
        az_ = az + 2.5
        ox, oy = ax, ay
        hit: dict[int, Terrain] = {}
        get_cell = cell_map.get
        for i in range(1, n + 1):
            frac = i * inv
            cx = int((ax_ + dx * frac) // 5) * 5
            cy = int((ay_ + dy * frac) // 5) * 5
            if cx == ox and cy == oy:
                continue
            ts = get_cell((cx, cy))
            if ts is not None:
                z = az_ + dz * frac
                for t in ts:
                    if t.base_z <= z <= t.base_z + t.height:
                        hit[id(t)] = t
        if not hit:
            res = []
        elif len(hit) == 1:
            res = list(hit.values())
        else:
            res = [t for t in self.terrain if id(t) in hit]
        self._crossed_cache[key] = res
        return res

    def visible(self, a, b):
        self._sync_terrain()
        if not self._cell_map:
            return True
        key = (a, b)
        cached = self._vis_cache.get(key)
        if cached is not None:
            return cached
        res = not any(t.opaque for t in self.crossed(a, b))
        self._vis_cache[key] = res
        return res

    def cover_objects(self, a, b):
        self._sync_terrain()
        if not self._cell_map:
            return []
        key = (a, b)
        cached = self._cover_obj_cache.get(key)
        if cached is not None:
            return cached
        res = sorted((t for t in self.crossed(a, b) if t.protection), key=lambda t: (-t.protection, t.id))
        self._cover_obj_cache[key] = res
        return res

    def cover(self, a, b, physical=False):
        self._sync_terrain()
        if not self._cell_map:
            return 0
        key = (a, b, physical)
        cached = self._cover_cache.get(key)
        if cached is not None:
            return cached
        res = max((t.protection for t in self.cover_objects(a, b) if not physical or t.physical), default=0)
        self._cover_cache[key] = res
        return res

    def passable(self, p):
        self._sync_terrain()
        cached = self._pass_cache.get(p)
        if cached is not None:
            return cached
        x, y, z = p
        if not (0 <= x < self.width and 0 <= y < self.height and x % 5 == 0 and y % 5 == 0 and z == self.elevations.get((x, y), 0)):
            self._pass_cache[p] = False
            return False
        ts = self._cell_map.get((x, y))
        res = True if ts is None else not any(t.solid and t.base_z <= z < t.base_z + t.height for t in ts)
        self._pass_cache[p] = res
        return res

    def neighbors(self, p):
        px, py, pz = p
        elev = self.elevations
        rough = self.rough
        for dx, dy in ((5, 0), (-5, 0), (0, 5), (0, -5)):
            nx = px + dx
            ny = py + dy
            nz = elev.get((nx, ny), 0)
            q = (nx, ny, nz)
            if self.passable(q) and abs(nz - pz) <= 5:
                yield q, (5 + abs(nz - pz)) * (2 if (nx, ny) in rough else 1)

    def reachable(self, start, budget, blocked=frozenset()):
        costs = {start: 0}
        paths = {start: ()}
        queue = deque([start])
        while queue:
            p = queue.popleft()
            p_cost = costs[p]
            p_path = paths[p]
            for q, c in self.neighbors(p):
                cost = p_cost + c
                if q in blocked or cost > budget or cost >= costs.get(q, float('inf')):
                    continue
                costs[q] = cost
                paths[q] = p_path + (q,)
                queue.append(q)
        return paths
