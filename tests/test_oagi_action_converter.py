# -----------------------------------------------------------------------------
#  Copyright (c) OpenAGI Foundation
#  All rights reserved.
#
#  This file is part of the official API project.
#  Licensed under the MIT License.
# -----------------------------------------------------------------------------

import logging

import pytest

from oagi.converters import OagiActionConverter, PyautoguiActionConvertor
from oagi.types import Action, ActionType


@pytest.fixture
def converter():
    return PyautoguiActionConvertor(logger=logging.getLogger("test"))


def _cmds(result: list[tuple[str, bool]]) -> list[str]:
    """Extract command strings from converter result tuples."""
    return [cmd for cmd, _ in result]


class TestBackwardCompatAlias:
    def test_oagi_action_converter_is_alias(self):
        assert OagiActionConverter is PyautoguiActionConvertor


class TestCoordinateBasedActions:
    @pytest.mark.parametrize(
        "action_type,argument,expected_cmd",
        [
            (ActionType.CLICK, "500, 300", "pyautogui.click(x=960, y=324)"),
            (ActionType.LEFT_DOUBLE, "400, 250", "pyautogui.doubleClick(x=768, y=270)"),
            (ActionType.LEFT_TRIPLE, "350, 200", "pyautogui.tripleClick(x=672, y=216)"),
            (
                ActionType.RIGHT_SINGLE,
                "600, 400",
                "pyautogui.rightClick(x=1152, y=432)",
            ),
        ],
        ids=["click", "double-click", "triple-click", "right-click"],
    )
    def test_click_actions(self, converter, action_type, argument, expected_cmd):
        action = Action(type=action_type, argument=argument, count=1)
        result = converter([action])
        assert len(result) == 1
        cmd, is_last = result[0]
        assert cmd == expected_cmd
        assert is_last is True


class TestDragAction:
    def test_drag_generates_two_commands(self, converter):
        action = Action(type=ActionType.DRAG, argument="100, 100, 500, 300", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 2
        assert "pyautogui.moveTo(192, 108)" in cmds[0]
        assert "pyautogui.dragTo(960, 324, duration=0.5)" in cmds[1]
        # Only last command should have is_last=True
        assert result[0][1] is False
        assert result[1][1] is True


class TestMouseMoveAction:
    def test_mouse_move_generates_moveto(self, converter):
        action = Action(type=ActionType.MOUSE_MOVE, argument="500, 300", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "pyautogui.moveTo(" in cmds[0]


class TestPressClickAction:
    def test_press_click_generates_keydown_click_keyup(self, converter):
        action = Action(type=ActionType.PRESS_CLICK, argument="ctrl;left_click;500, 300", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 3
        assert "pyautogui.keyDown('ctrl')" == cmds[0]
        assert "pyautogui.click(" in cmds[1]
        assert "pyautogui.keyUp('ctrl')" == cmds[2]

    def test_press_click_right_click(self, converter):
        action = Action(type=ActionType.PRESS_CLICK, argument="shift;right_click;100, 200", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 3
        assert "pyautogui.keyDown('shift')" == cmds[0]
        assert "pyautogui.rightClick(" in cmds[1]
        assert "pyautogui.keyUp('shift')" == cmds[2]

    def test_press_click_multiple_modifiers(self, converter):
        action = Action(type=ActionType.PRESS_CLICK, argument="ctrl+shift;left_click;500, 300", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 5
        assert "pyautogui.keyDown('ctrl')" == cmds[0]
        assert "pyautogui.keyDown('shift')" == cmds[1]
        assert "pyautogui.click(" in cmds[2]
        assert "pyautogui.keyUp('shift')" == cmds[3]
        assert "pyautogui.keyUp('ctrl')" == cmds[4]


class TestHotkeyAction:
    def test_hotkey_conversion(self, converter):
        action = Action(type=ActionType.HOTKEY, argument="ctrl+c", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "pyautogui.hotkey('ctrl', 'c', interval=0.1)" in cmds[0]


class TestTypeAction:
    def test_short_ascii_uses_pynput(self, converter):
        action = Action(type=ActionType.TYPE, argument="Hello World", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "PynputController().type('Hello World')" == cmds[0]

    def test_unicode_uses_smart_paste(self, converter):
        action = Action(type=ActionType.TYPE, argument="你好世界", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "_smart_paste('你好世界')" == cmds[0]

    def test_multiline_uses_smart_paste(self, converter):
        action = Action(type=ActionType.TYPE, argument="line1\nline2", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "_smart_paste(" in cmds[0]

    def test_long_text_uses_smart_paste(self, converter):
        long_text = "a" * 201
        action = Action(type=ActionType.TYPE, argument=long_text, count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "_smart_paste(" in cmds[0]

    @pytest.mark.parametrize(
        "argument,expected_substr",
        [
            (" ", " "),
            ('"Hello World"', '"Hello World"'),
            ("it's a test", "it's a test"),
            ('"reportMissingImports": "none"', '"reportMissingImports": "none"'),
            ('=TEXT(C2,"0000000")', '=TEXT(C2,"0000000")'),
            ('find . -name "*.php"', 'find . -name "*.php"'),
            (")", ")"),
        ],
        ids=[
            "space",
            "double-quoted-text",
            "apostrophe",
            "json-config",
            "excel-formula",
            "shell-find",
            "right-paren",
        ],
    )
    def test_type_preserves_content(self, converter, argument, expected_substr):
        """Type content (spaces, quotes, parens) is preserved as literal text."""
        action = Action(type=ActionType.TYPE, argument=argument, count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert expected_substr in cmds[0]


class TestScrollAction:
    @pytest.mark.parametrize(
        "direction,expected_amount",
        [("up", 2), ("down", -2)],
        ids=["scroll-up", "scroll-down"],
    )
    def test_scroll_conversion(self, converter, direction, expected_amount):
        action = Action(
            type=ActionType.SCROLL, argument=f"500, 300, {direction}", count=1
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 2
        assert "pyautogui.moveTo(960, 324)" in cmds[0]
        assert f"pyautogui.scroll({expected_amount})" in cmds[1]


class TestSpecialActions:
    def test_wait_action(self, converter):
        action = Action(type=ActionType.WAIT, argument="", count=1)
        result = converter([action])
        cmds = _cmds(result)
        assert "WAIT(1.0)" in cmds[0]

    def test_finish_action(self, converter):
        action = Action(type=ActionType.FINISH, argument="", count=1)
        result = converter([action])
        assert result[0][0] == "DONE"

    def test_fail_action(self, converter):
        action = Action(type=ActionType.FAIL, argument="", count=1)
        result = converter([action])
        assert result[0][0] == "FAIL"

    def test_duplicate_terminal_actions_raises(self, converter):
        actions = [
            Action(type=ActionType.FINISH, argument="", count=1),
            Action(type=ActionType.FAIL, argument="", count=1),
        ]
        with pytest.raises(ValueError, match="Duplicate finish\\(\\)/fail\\(\\)"):
            converter(actions)


class TestActionStringToStep:
    def test_pyautogui_command(self, converter):
        step = converter.action_string_to_step("pyautogui.click(x=100, y=200)")
        assert step["type"] == "pyautogui"
        assert step["parameters"]["code"] == "pyautogui.click(x=100, y=200)"

    def test_pynput_command(self, converter):
        step = converter.action_string_to_step("PynputController().type('hello')")
        assert step["type"] == "pyautogui"
        assert step["parameters"]["code"] == "PynputController().type('hello')"

    def test_smart_paste_command(self, converter):
        step = converter.action_string_to_step("_smart_paste('hello')")
        assert step["type"] == "pyautogui"
        assert step["parameters"]["code"] == "_smart_paste('hello')"

    def test_wait_command(self, converter):
        step = converter.action_string_to_step("WAIT(5)")
        assert step["type"] == "sleep"
        assert step["parameters"]["seconds"] == 5.0

    def test_done_command(self, converter):
        step = converter.action_string_to_step("DONE")
        assert step["type"] == "sleep"
        assert step["parameters"]["seconds"] == 0

    def test_fail_command(self, converter):
        step = converter.action_string_to_step("FAIL")
        assert step["type"] == "sleep"
        assert step["parameters"]["seconds"] == 0


class TestMultipleActions:
    def test_action_count(self, converter):
        action = Action(type=ActionType.CLICK, argument="500, 300", count=3)
        result = converter([action])
        cmds = _cmds(result)
        # Each click generates 1 command, repeated 3 times
        assert len(cmds) == 3
        # All should be the same click command
        assert all(cmd == "pyautogui.click(x=960, y=324)" for cmd in cmds)
        # Only the last should have is_last=True
        assert result[0][1] is False
        assert result[1][1] is False
        assert result[2][1] is True

    def test_drag_count(self, converter):
        action = Action(type=ActionType.DRAG, argument="100, 100, 500, 300", count=2)
        result = converter([action])
        # Drag generates 2 commands, repeated 2 times = 4 total
        assert len(result) == 4
        # is_last only on the very last command
        assert [is_last for _, is_last in result] == [False, False, False, True]


class TestStructuredActions:
    """Test _convert_structured_action path (raw_arguments populated)."""

    def test_click_structured(self, converter):
        action = Action(
            type=ActionType.CLICK, argument="500, 300",
            raw_arguments={"action": "left_click", "coordinate": [500, 300]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["pyautogui.click(x=960, y=324)"]

    def test_double_click_structured(self, converter):
        action = Action(
            type=ActionType.LEFT_DOUBLE, argument="400, 250",
            raw_arguments={"action": "double_click", "coordinate": [400, 250]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["pyautogui.doubleClick(x=768, y=270)"]

    def test_right_click_structured(self, converter):
        action = Action(
            type=ActionType.RIGHT_SINGLE, argument="600, 400",
            raw_arguments={"action": "right_click", "coordinate": [600, 400]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["pyautogui.rightClick(x=1152, y=432)"]

    def test_mouse_move_structured(self, converter):
        action = Action(
            type=ActionType.MOUSE_MOVE, argument="500, 300",
            raw_arguments={"action": "mouse_move", "coordinate": [500, 300]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["pyautogui.moveTo(960, 324)"]

    def test_drag_structured(self, converter):
        action = Action(
            type=ActionType.DRAG, argument="100, 100, 500, 300",
            raw_arguments={"action": "left_click_drag", "start_coordinate": [100, 100], "coordinate": [500, 300]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 2
        assert "pyautogui.moveTo(192, 108)" == cmds[0]
        assert "pyautogui.dragTo(960, 324, duration=0.5)" == cmds[1]

    def test_hotkey_structured(self, converter):
        action = Action(
            type=ActionType.HOTKEY, argument="ctrl+c",
            raw_arguments={"action": "key", "keys": ["ctrl", "c"]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "pyautogui.hotkey('ctrl', 'c', interval=0.1)" in cmds[0]

    def test_type_structured(self, converter):
        action = Action(
            type=ActionType.TYPE, argument="Hello World",
            raw_arguments={"action": "type", "text": "Hello World"},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 1
        assert "Hello World" in cmds[0]

    def test_scroll_structured(self, converter):
        action = Action(
            type=ActionType.SCROLL, argument="500, 300, up",
            raw_arguments={"action": "scroll", "coordinate": [500, 300], "direction": "up"},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 2
        assert "pyautogui.moveTo(960, 324)" in cmds[0]
        assert "pyautogui.scroll(2)" in cmds[1]

    def test_wait_structured(self, converter):
        action = Action(
            type=ActionType.WAIT, argument="3.0",
            raw_arguments={"action": "wait", "time": 3.0},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["WAIT(3.0)"]

    def test_finish_structured(self, converter):
        action = Action(
            type=ActionType.FINISH, argument="",
            raw_arguments={"action": "terminate", "status": "success"},
        )
        result = converter([action])
        assert result[0][0] == "DONE"

    def test_fail_structured(self, converter):
        action = Action(
            type=ActionType.FAIL, argument="",
            raw_arguments={"action": "terminate", "status": "failure"},
        )
        result = converter([action])
        assert result[0][0] == "FAIL"

    def test_press_click_structured(self, converter):
        action = Action(
            type=ActionType.PRESS_CLICK, argument="ctrl;left_click;500, 300",
            raw_arguments={"action": "press_click", "keys": ["ctrl"], "click_type": "left_click", "coordinate": [500, 300]},
        )
        result = converter([action])
        cmds = _cmds(result)
        assert len(cmds) == 3
        assert cmds[0] == "pyautogui.keyDown('ctrl')"
        assert "pyautogui.click(" in cmds[1]
        assert cmds[2] == "pyautogui.keyUp('ctrl')"

    def test_structured_matches_string_path(self, converter):
        """Structured and string paths produce identical output for all action types."""
        cases = [
            (ActionType.CLICK, "500, 300", {"action": "left_click", "coordinate": [500, 300]}),
            (ActionType.LEFT_DOUBLE, "400, 250", {"action": "double_click", "coordinate": [400, 250]}),
            (ActionType.RIGHT_SINGLE, "600, 400", {"action": "right_click", "coordinate": [600, 400]}),
            (ActionType.MOUSE_MOVE, "500, 300", {"action": "mouse_move", "coordinate": [500, 300]}),
            (ActionType.DRAG, "100, 100, 500, 300", {"action": "left_click_drag", "start_coordinate": [100, 100], "coordinate": [500, 300]}),
            (ActionType.HOTKEY, "ctrl+c", {"action": "key", "keys": ["ctrl", "c"]}),
            (ActionType.TYPE, "Hello World", {"action": "type", "text": "Hello World"}),
            (ActionType.SCROLL, "500, 300, up", {"action": "scroll", "coordinate": [500, 300], "direction": "up"}),
            (ActionType.WAIT, "3.0", {"action": "wait", "time": 3.0}),
            (ActionType.FINISH, "", {"action": "terminate", "status": "success"}),
            (ActionType.FAIL, "", {"action": "terminate", "status": "failure"}),
        ]
        for action_type, argument, raw_args in cases:
            string_action = Action(type=action_type, argument=argument)
            structured_action = Action(type=action_type, argument=argument, raw_arguments=raw_args)
            string_result = _cmds(converter([string_action]))
            structured_result = _cmds(converter([structured_action]))
            assert string_result == structured_result, (
                f"Mismatch for {action_type.value}: string={string_result} structured={structured_result}"
            )

    def test_no_raw_arguments_uses_string_path(self, converter):
        """When raw_arguments is None, the legacy string parsing path is used."""
        action = Action(type=ActionType.CLICK, argument="500, 300")
        assert action.raw_arguments is None
        result = converter([action])
        cmds = _cmds(result)
        assert cmds == ["pyautogui.click(x=960, y=324)"]


class TestCoordinateValidation:
    @pytest.mark.parametrize(
        "argument,match_pattern",
        [
            ("-10, 500", "x coordinate .* out of valid range"),
            ("500, -10", "y coordinate .* out of valid range"),
            ("1050, 500", "x coordinate .* out of valid range"),
            ("500, 1050", "y coordinate .* out of valid range"),
        ],
        ids=["neg-x", "neg-y", "over-x", "over-y"],
    )
    def test_rejects_out_of_range(self, converter, argument, match_pattern):
        action = Action(type=ActionType.CLICK, argument=argument, count=1)
        # Coordinates always validated, wraps in RuntimeError from __call__
        with pytest.raises(RuntimeError, match=match_pattern):
            converter([action])

    def test_boundary_1000_clamps_to_max(self, converter):
        """Coordinates at exactly 1000 are valid but clamped to screen edge."""
        action = Action(type=ActionType.CLICK, argument="1000, 1000", count=1)
        result = converter([action])
        assert result[0][0] == "pyautogui.click(x=1919, y=1079)"

    @pytest.mark.parametrize(
        "action_type,argument",
        [
            (ActionType.DRAG, "500, 500, 1100, 500"),
            (ActionType.SCROLL, "1100, 500, up"),
        ],
        ids=["drag-over-range", "scroll-over-range"],
    )
    def test_other_actions_reject_out_of_range(self, converter, action_type, argument):
        action = Action(type=action_type, argument=argument, count=1)
        with pytest.raises(RuntimeError, match="x coordinate .* out of valid range"):
            converter([action])
