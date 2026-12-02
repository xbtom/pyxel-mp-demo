from pyxel_mp_demo.physics import ARENA_PLATFORMS, PlayerBody, step_player


def test_player_moves_horizontally() -> None:
    player = PlayerBody()

    step_player(
        player, move_dir=1, jump_pressed=False, jump_held=False, drop_pressed=False
    )

    assert player.x > 124.0
    assert player.vx > 0
    assert player.facing == 1


def test_player_jumps_when_grounded() -> None:
    player = PlayerBody()

    step_player(
        player, move_dir=0, jump_pressed=True, jump_held=True, drop_pressed=False
    )

    assert player.y < 118.0
    assert player.vy < 0
    assert not player.on_ground


def test_player_lands_on_one_way_platform() -> None:
    player = PlayerBody(x=100.0, y=66.0, vy=1.0, on_ground=False)
    platform = (ARENA_PLATFORMS[3],)

    step_player(
        player,
        move_dir=0,
        jump_pressed=False,
        jump_held=False,
        drop_pressed=False,
        platforms=platform,
    )

    assert player.y == 66.0
    assert player.vy == 0.0
    assert player.on_ground


def test_player_drops_through_one_way_platform() -> None:
    player = PlayerBody(x=40.0, y=90.0, on_ground=True)
    platform = (ARENA_PLATFORMS[1],)

    step_player(
        player,
        move_dir=0,
        jump_pressed=False,
        jump_held=False,
        drop_pressed=True,
        platforms=platform,
    )

    assert player.y > 90.0
    assert not player.on_ground
