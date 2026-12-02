"""Pyxel multiplayer platformer demo entrypoint."""

from __future__ import annotations

import pyxel

if __package__:
    from .net import MultiplayerClient
    from .physics import (
        ARENA_PLATFORMS,
        PLAYER_H,
        PLAYER_W,
        SCREEN_H,
        SCREEN_W,
        PlayerBody,
        step_player,
    )
else:
    from net import MultiplayerClient
    from physics import (
        ARENA_PLATFORMS,
        PLAYER_H,
        PLAYER_W,
        SCREEN_H,
        SCREEN_W,
        PlayerBody,
        step_player,
    )

# Fixed background star positions: (x, y, phase)
STARS = (
    (18, 22, 0),
    (54, 16, 15),
    (89, 34, 30),
    (132, 19, 45),
    (171, 29, 10),
    (212, 15, 25),
    (240, 38, 40),
    (42, 68, 20),
    (145, 52, 5),
    (226, 74, 35),
)


class App:
    """Pyxel client managing local movement, jumping, and remote player rendering."""

    def __init__(self) -> None:
        pyxel.init(SCREEN_W, SCREEN_H, title="Pyxel Multiplayer Demo", fps=60)
        self.body = PlayerBody()
        self.net = MultiplayerClient()
        self._applied_spawn = False
        self._was_on_ground = True
        pyxel.run(self.update, self.draw)

    def update(self) -> None:
        self.net.poll()

        if not self._applied_spawn and self.net.spawn_pos is not None:
            self.body.x, self.body.y = self.net.spawn_pos
            self._applied_spawn = True
            self.net.send_state(
                self.body.x,
                self.body.y,
                self.body.vx,
                self.body.vy,
                self.body.facing,
                self.body.on_ground,
                force=True,
            )

        move_dir = 0
        if (
            pyxel.btn(pyxel.KEY_LEFT)
            or pyxel.btn(pyxel.KEY_A)
            or pyxel.btn(pyxel.GAMEPAD1_BUTTON_DPAD_LEFT)
        ):
            move_dir -= 1
        if (
            pyxel.btn(pyxel.KEY_RIGHT)
            or pyxel.btn(pyxel.KEY_D)
            or pyxel.btn(pyxel.GAMEPAD1_BUTTON_DPAD_RIGHT)
        ):
            move_dir += 1

        jump_pressed = (
            pyxel.btnp(pyxel.KEY_UP)
            or pyxel.btnp(pyxel.KEY_W)
            or pyxel.btnp(pyxel.KEY_SPACE)
            or pyxel.btnp(pyxel.GAMEPAD1_BUTTON_A)
            or pyxel.btnp(pyxel.GAMEPAD1_BUTTON_DPAD_UP)
        )
        jump_held = (
            pyxel.btn(pyxel.KEY_UP)
            or pyxel.btn(pyxel.KEY_W)
            or pyxel.btn(pyxel.KEY_SPACE)
            or pyxel.btn(pyxel.GAMEPAD1_BUTTON_A)
            or pyxel.btn(pyxel.GAMEPAD1_BUTTON_DPAD_UP)
        )
        drop_pressed = (
            pyxel.btnp(pyxel.KEY_DOWN)
            or pyxel.btnp(pyxel.KEY_S)
            or pyxel.btnp(pyxel.GAMEPAD1_BUTTON_DPAD_DOWN)
        )

        step_player(self.body, move_dir, jump_pressed, jump_held, drop_pressed)

        landed_or_jumped = self.body.on_ground != self._was_on_ground
        self._was_on_ground = self.body.on_ground

        self.net.send_state(
            self.body.x,
            self.body.y,
            self.body.vx,
            self.body.vy,
            self.body.facing,
            self.body.on_ground,
            force=jump_pressed or landed_or_jumped,
        )

    def draw(self) -> None:
        # Night sky backdrop
        pyxel.cls(1)
        pyxel.rect(0, 96, SCREEN_W, 48, 5)
        pyxel.rect(0, 114, SCREEN_W, 30, 1)

        # Twinkling stars
        for sx, sy, phase in STARS:
            col = 7 if ((pyxel.frame_count + phase) // 24) % 3 == 0 else 6
            pyxel.pset(sx, sy, col)

        # Arena side boundary markers
        pyxel.rect(0, 0, 4, SCREEN_H - 16, 0)
        pyxel.rect(SCREEN_W - 4, 0, 4, SCREEN_H - 16, 0)

        # Platforms
        for plat in ARENA_PLATFORMS:
            if plat.one_way:
                pyxel.rect(plat.x, plat.y + 1, plat.w, plat.h - 1, 4)
                pyxel.rect(plat.x, plat.y, plat.w, 2, 9)
                pyxel.line(plat.x, plat.y, plat.x + plat.w - 1, plat.y, 10)
            else:
                pyxel.rect(plat.x, plat.y, plat.w, plat.h, 4)
                pyxel.rect(plat.x, plat.y, plat.w, 3, 11)
                pyxel.rect(plat.x, plat.y + 3, plat.w, 1, 3)

        # Remote players
        for remote in self.net.remote_players.values():
            walk_phase = (pyxel.frame_count // 6) % 2 if abs(remote.vx) > 0.2 else 0
            self._draw_character(
                x=round(remote.x),
                y=round(remote.y),
                color=remote.color,
                facing=remote.facing,
                on_ground=remote.on_ground,
                walk_phase=walk_phase,
                label=remote.id,
                is_local=False,
            )

        # Local player (drawn on top)
        local_walk = int(self.body.anim_tick) % 2 if abs(self.body.vx) > 0.15 else 0
        self._draw_character(
            x=round(self.body.x),
            y=round(self.body.y),
            color=self.net.player_color,
            facing=self.body.facing,
            on_ground=self.body.on_ground,
            walk_phase=local_walk,
            label=self.net.player_id or "YOU",
            is_local=True,
        )

        self._draw_hud()

    def _draw_character(
        self,
        x: int,
        y: int,
        color: int,
        facing: int,
        on_ground: bool,
        walk_phase: int,
        label: str,
        is_local: bool,
    ) -> None:
        # Subtle shadow when near floor/platform
        if on_ground:
            pyxel.line(x + 1, y + PLAYER_H, x + PLAYER_W - 2, y + PLAYER_H, 0)

        # Body & head
        pyxel.rect(x + 1, y, PLAYER_W - 2, PLAYER_H - 2, color)
        pyxel.rect(x, y + 2, PLAYER_W, PLAYER_H - 5, color)

        # Eyes looking in facing direction
        eye_x = x + (5 if facing > 0 else 1)
        pyxel.rect(eye_x, y + 3, 2, 2, 7)
        pupil_x = eye_x + (1 if facing > 0 else 0)
        pyxel.pset(pupil_x, y + 4, 0)

        # Feet animation
        if not on_ground:
            pyxel.rect(x + 1, y + PLAYER_H - 3, 2, 2, color)
            pyxel.rect(x + PLAYER_W - 3, y + PLAYER_H - 3, 2, 2, color)
        elif walk_phase == 1:
            pyxel.rect(x + 1, y + PLAYER_H - 2, 2, 2, color)
            pyxel.rect(x + PLAYER_W - 3, y + PLAYER_H - 3, 2, 2, color)
        else:
            pyxel.rect(x + 1, y + PLAYER_H - 2, 2, 2, color)
            pyxel.rect(x + PLAYER_W - 3, y + PLAYER_H - 2, 2, 2, color)

        # Name tag above head
        label_w = len(label) * 4
        label_x = x + (PLAYER_W - label_w) // 2
        label_y = max(12, y - 8)
        pyxel.text(label_x + 1, label_y + 1, label, 0)
        pyxel.text(label_x, label_y, label, 7 if is_local else 6)

        if is_local:
            cx = x + PLAYER_W // 2
            pyxel.pset(cx, label_y - 2, 10)
            pyxel.line(cx - 1, label_y - 3, cx + 1, label_y - 3, 10)

    def _draw_hud(self) -> None:
        pyxel.rect(0, 0, SCREEN_W, 11, 0)
        status_color = (
            11
            if self.net.status == "ONLINE"
            else 10
            if self.net.status == "CONNECTING"
            else 8
        )
        total_players = 1 + len(self.net.remote_players)
        transport = "P2P" if self.net.using_p2p else "WS"
        left_text = f"{self.net.status} ({total_players}) {transport}"
        pyxel.text(5, 3, left_text, status_color)

        right_parts = [f"ROOM:{self.net.room}"]
        if self.net.latency_ms is not None:
            right_parts.append(f"{self.net.latency_ms}ms")
        right_text = " ".join(right_parts)
        pyxel.text(SCREEN_W - len(right_text) * 4 - 5, 3, right_text, 6)

        hint = "A/D:MOVE  W/SPACE:JUMP  S:DROP"
        pyxel.text((SCREEN_W - len(hint) * 4) // 2, SCREEN_H - 9, hint, 7)


def main() -> None:
    App()


if __name__ == "__main__":
    main()
