"""Milo 的行为规则和移动轨迹。这里不依赖 Qt，可以用模拟时间测试。"""
from dataclasses import dataclass
from math import hypot, pi, sin

LOOK_AFTER = 20.0
WANDER_AFTER = 45.0
WANDER_INTERVAL = 75.0
SLEEP_AFTER = 300.0
GREETING = 1.45
HOVER_SECONDS = 1.1
HOVER_COOLDOWN = 45.0


@dataclass(frozen=True)
class Decision:
    pose: str
    wander: bool = False


class Companion:
    def __init__(self):
        self.manual = None
        self.wink_until = 0.0
        self.hover_since = None
        self.next_wink = 0.0
        self.next_walk = WANDER_AFTER
        self.asleep = False

    def choose(self, pose):
        """手动姿态优先，直到用户切回自动。"""
        self.manual = pose
        self.wink_until = 0.0
        self.hover_since = None
        self.asleep = False

    def greet(self, now):
        self.wink_until = now + GREETING
        self.next_wink = now + HOVER_COOLDOWN

    def tick(self, now, idle, *, hovering=False, fixed=False, busy=False):
        # idle 是系统空闲秒数。读不到时按正在使用电脑处理。
        idle = max(0.0, idle or 0.0)
        if idle < WANDER_AFTER:
            self.next_walk = WANDER_AFTER
        if self.manual:
            return Decision(self.manual)
        if busy:
            self.asleep = False
            self.hover_since = None
            return Decision("think")

        if idle >= SLEEP_AFTER:
            self.asleep = True
            self.hover_since = None
            self.wink_until = 0.0
            return Decision("sleep")
        if self.asleep:
            self.asleep = False
            self.greet(now)

        if not hovering:
            self.hover_since = None
        elif self.hover_since is None:
            self.hover_since = now
        elif now >= self.next_wink and now - self.hover_since >= HOVER_SECONDS:
            self.greet(now)
            self.hover_since = float("inf")  # 移开再靠近才会重新触发。

        if now < self.wink_until:
            return Decision("happy")
        if LOOK_AFTER <= idle < LOOK_AFTER + 5.0:
            return Decision("think")
        if not fixed and idle >= self.next_walk:
            self.next_walk = idle + WANDER_INTERVAL
            return Decision("idle", wander=True)
        return Decision("idle")


@dataclass(frozen=True)
class Bounds:
    """给定窗口尺寸后，左上角在当前显示器工作区内的可取范围。"""
    left: int
    top: int
    right: int
    bottom: int

    @classmethod
    def screen(cls, x, y, width, height, size):
        return cls(x, y, x + max(0, width - size), y + max(0, height - size))

    def clamp(self, x, y):
        return (max(self.left, min(self.right, round(x))),
                max(self.top, min(self.bottom, round(y))))

    def home(self):
        return self.clamp(self.right - 12, self.bottom - 4)

    def destination(self, x, y, distance):
        # 从任意位置落到工作区底边，沿底边向空间更大的一侧短途移动。
        direction = -1 if x - self.left > self.right - x else 1
        return self.clamp(x + direction * distance, self.bottom)


@dataclass(frozen=True)
class Flight:
    origin: tuple[int, int]
    target: tuple[int, int]
    start: float
    automatic: bool
    bounds: Bounds

    @property
    def duration(self):
        dx = self.origin[0] - self.target[0]
        dy = self.origin[1] - self.target[1]
        return min(5.5, max(1.7, hypot(dx, dy) / 90))

    def at(self, now):
        t = max(0.0, min(1.0, (now - self.start) / self.duration))
        eased = t * t * (3.0 - 2.0 * t)
        x = self.origin[0] + (self.target[0] - self.origin[0]) * eased
        y = self.origin[1] + (self.target[1] - self.origin[1]) * eased
        return self.bounds.clamp(x, y - 36 * sin(pi * eased)), t >= 1.0
