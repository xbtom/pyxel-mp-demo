"""Pure-Python 2D platformer physics and arena layout."""

from dataclasses import dataclass

SCREEN_W = 256
SCREEN_H = 144

PLAYER_W = 8
PLAYER_H = 10

MOVE_SPEED = 1.65
GROUND_ACCEL = 0.42
AIR_ACCEL = 0.26
GROUND_FRICTION = 0.70
AIR_FRICTION = 0.90

GRAVITY = 0.24
MAX_FALL_SPEED = 4.2
JUMP_VELOCITY = -4.3
JUMP_CUT_MULTIPLIER = 0.55
COYOTE_FRAMES = 5
DROP_THROUGH_FRAMES = 10


@dataclass(frozen=True)
class Platform:
    x: int
    y: int
    w: int
    h: int
    one_way: bool = False


ARENA_PLATFORMS: tuple[Platform, ...] = (
    # Solid ground floor
    Platform(0, 128, SCREEN_W, 16, one_way=False),
    # Lower side ledges
    Platform(20, 100, 56, 5, one_way=True),
    Platform(180, 100, 56, 5, one_way=True),
    # Center mid ledge
    Platform(92, 76, 72, 5, one_way=True),
    # Upper side ledges
    Platform(30, 50, 50, 5, one_way=True),
    Platform(176, 50, 50, 5, one_way=True),
)


@dataclass
class PlayerBody:
    x: float = 124.0
    y: float = 118.0
    vx: float = 0.0
    vy: float = 0.0
    facing: int = 1
    on_ground: bool = True
    coyote_timer: int = 0
    drop_timer: int = 0
    anim_tick: float = 0.0


def _overlaps_x(ax: float, aw: int, bx: float, bw: int) -> bool:
    return ax + aw > bx and ax < bx + bw


def step_player(
    body: PlayerBody,
    move_dir: int,
    jump_pressed: bool,
    jump_held: bool,
    drop_pressed: bool,
    platforms: tuple[Platform, ...] = ARENA_PLATFORMS,
) -> PlayerBody:
    """Advance local player physics by one fixed frame (1/60s)."""
    # Horizontal movement
    accel = GROUND_ACCEL if body.on_ground else AIR_ACCEL
    friction = GROUND_FRICTION if body.on_ground else AIR_FRICTION

    if move_dir != 0:
        body.facing = 1 if move_dir > 0 else -1
        target_vx = move_dir * MOVE_SPEED
        if body.vx < target_vx:
            body.vx = min(target_vx, body.vx + accel)
        elif body.vx > target_vx:
            body.vx = max(target_vx, body.vx - accel)
    else:
        body.vx *= friction
        if abs(body.vx) < 0.05:
            body.vx = 0.0

    # Drop through one-way platforms
    if body.drop_timer > 0:
        body.drop_timer -= 1
    if drop_pressed and body.on_ground:
        body.drop_timer = DROP_THROUGH_FRAMES
        body.on_ground = False
        body.coyote_timer = 0

    # Coyote time & jump
    if body.on_ground:
        body.coyote_timer = COYOTE_FRAMES
    elif body.coyote_timer > 0:
        body.coyote_timer -= 1

    if jump_pressed and body.coyote_timer > 0:
        body.vy = JUMP_VELOCITY
        body.on_ground = False
        body.coyote_timer = 0

    # Variable jump height on release
    if not jump_held and body.vy < -1.2:
        body.vy *= JUMP_CUT_MULTIPLIER

    # Gravity
    body.vy = min(MAX_FALL_SPEED, body.vy + GRAVITY)

    # Horizontal step + solid side collisions
    next_x = body.x + body.vx
    min_x = 4.0
    max_x = float(SCREEN_W - PLAYER_W - 4)
    if next_x < min_x:
        next_x = min_x
        body.vx = 0.0
    elif next_x > max_x:
        next_x = max_x
        body.vx = 0.0

    for plat in platforms:
        if plat.one_way:
            continue
        if body.y + PLAYER_H > plat.y and body.y < plat.y + plat.h:
            if (
                body.vx > 0
                and body.x + PLAYER_W <= plat.x
                and next_x + PLAYER_W > plat.x
            ):
                next_x = float(plat.x - PLAYER_W)
                body.vx = 0.0
            elif body.vx < 0 and body.x >= plat.x + plat.w and next_x < plat.x + plat.w:
                next_x = float(plat.x + plat.w)
                body.vx = 0.0
    body.x = next_x

    # Vertical step + platform landing
    prev_bottom = body.y + PLAYER_H
    next_y = body.y + body.vy
    next_bottom = next_y + PLAYER_H
    landed = False

    for plat in platforms:
        if not _overlaps_x(body.x, PLAYER_W, plat.x, plat.w):
            continue

        if plat.one_way:
            if body.drop_timer > 0:
                continue
            if body.vy >= 0 and prev_bottom <= plat.y + 0.5 and next_bottom >= plat.y:
                next_y = float(plat.y - PLAYER_H)
                body.vy = 0.0
                landed = True
                break
        else:
            if body.vy >= 0 and prev_bottom <= plat.y + 0.5 and next_bottom >= plat.y:
                next_y = float(plat.y - PLAYER_H)
                body.vy = 0.0
                landed = True
                break
            if body.vy < 0 and body.y >= plat.y + plat.h and next_y < plat.y + plat.h:
                next_y = float(plat.y + plat.h)
                body.vy = 0.0

    if next_y < 0.0:
        next_y = 0.0
        if body.vy < 0:
            body.vy = 0.0

    body.y = next_y
    body.on_ground = landed

    if body.on_ground and abs(body.vx) > 0.15:
        body.anim_tick += abs(body.vx) * 0.22
    else:
        body.anim_tick = 0.0

    return body
