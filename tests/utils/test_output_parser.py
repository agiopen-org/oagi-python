# -----------------------------------------------------------------------------
#  Copyright (c) OpenAGI Foundation
#  All rights reserved.
#
#  This file is part of the official API project.
#  Licensed under the MIT License.
# -----------------------------------------------------------------------------

import pytest

from oagi.types import ActionType, Step
from oagi.utils.output_parser import _parse_action, _split_actions, parse_raw_output
from oagi.utils.prompt_builder import build_prompt


class TestParseRawOutput:
    """Test parse_raw_output function."""

    def test_parse_single_click_action(self):
        raw = "<|think_start|>Click the button<|think_end|>\n<|action_start|>click(300, 150)<|action_end|>"
        step = parse_raw_output(raw)

        assert step.reason == "Click the button"
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK
        assert step.actions[0].argument == "300, 150"
        assert step.stop is False

    def test_parse_finish_action_sets_stop(self):
        raw = "<|think_start|>Task complete<|think_end|>\n<|action_start|>finish()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.reason == "Task complete"
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.FINISH
        assert step.stop is True

    def test_parse_fail_action_sets_stop(self):
        raw = "<|think_start|>Task is infeasible<|think_end|>\n<|action_start|>fail()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.reason == "Task is infeasible"
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.FAIL
        assert step.stop is True

    def test_parse_multiple_actions_with_ampersand(self):
        raw = "<|think_start|>Do two things<|think_end|>\n<|action_start|>click(100, 200) & type(hello)<|action_end|>"
        step = parse_raw_output(raw)

        assert step.reason == "Do two things"
        assert len(step.actions) == 2
        assert step.actions[0].type == ActionType.CLICK
        assert step.actions[1].type == ActionType.TYPE

    def test_parse_empty_output(self):
        step = parse_raw_output("")

        assert step.reason == ""
        assert step.actions == []
        assert step.stop is False

    def test_parse_missing_think_tags(self):
        raw = "<|action_start|>click(100, 200)<|action_end|>"
        step = parse_raw_output(raw)

        assert step.reason == ""
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK

    def test_parse_missing_action_tags(self):
        raw = "<|think_start|>Just thinking<|think_end|>"
        step = parse_raw_output(raw)

        assert step.reason == "Just thinking"
        assert step.actions == []
        assert step.stop is False

    def test_parse_multiline_reason(self):
        raw = "<|think_start|>First line\nSecond line\nThird line<|think_end|>\n<|action_start|>click(100, 200)<|action_end|>"
        step = parse_raw_output(raw)

        assert "First line" in step.reason
        assert "Second line" in step.reason
        assert "Third line" in step.reason

    def test_parse_all_action_types(self):
        raw = """<|think_start|>Test all actions<|think_end|>
<|action_start|>click(100, 200) & left_double(200, 300) & left_triple(300, 400) & right_single(400, 500) & drag(100, 100, 500, 500) & hotkey(ctrl+c) & type(hello) & scroll(500, 300, up) & wait() & finish()<|action_end|>"""
        step = parse_raw_output(raw)

        assert len(step.actions) == 10
        assert step.actions[0].type == ActionType.CLICK
        assert step.actions[1].type == ActionType.LEFT_DOUBLE
        assert step.actions[2].type == ActionType.LEFT_TRIPLE
        assert step.actions[3].type == ActionType.RIGHT_SINGLE
        assert step.actions[4].type == ActionType.DRAG
        assert step.actions[5].type == ActionType.HOTKEY
        assert step.actions[6].type == ActionType.TYPE
        assert step.actions[7].type == ActionType.SCROLL
        assert step.actions[8].type == ActionType.WAIT
        assert step.actions[9].type == ActionType.FINISH
        assert step.stop is True

    def test_parse_invalid_action_skipped(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>click(100, 200) & invalid_action() & type(hello)<|action_end|>"
        step = parse_raw_output(raw)

        assert len(step.actions) == 2
        assert step.actions[0].type == ActionType.CLICK
        assert step.actions[1].type == ActionType.TYPE

    def test_parse_type_with_multiline_content(self):
        raw = "<|think_start|>Type multiline<|think_end|>\n<|action_start|>type(line1\nline2\nline3)<|action_end|>"
        step = parse_raw_output(raw)

        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.TYPE
        assert step.actions[0].argument == "line1\nline2\nline3"


class TestSplitActions:
    """Test _split_actions function."""

    def test_split_single_action(self):
        result = _split_actions("click(100, 200)")
        assert result == ["click(100, 200)"]

    def test_split_multiple_actions(self):
        result = _split_actions("click(100, 200) & type(hello)")
        assert result == ["click(100, 200)", "type(hello)"]

    def test_split_preserves_nested_parentheses(self):
        result = _split_actions("type(func(a, b)) & click(100, 200)")
        assert result == ["type(func(a, b))", "click(100, 200)"]

    def test_split_empty_string(self):
        result = _split_actions("")
        assert result == []

    def test_split_whitespace_handling(self):
        result = _split_actions("  click(100, 200)   &   type(hello)  ")
        assert result == ["click(100, 200)", "type(hello)"]

    def test_split_no_ampersand(self):
        result = _split_actions("click(100, 200)")
        assert result == ["click(100, 200)"]

    def test_split_three_actions(self):
        result = _split_actions("click(100, 200) & type(hello) & finish()")
        assert result == ["click(100, 200)", "type(hello)", "finish()"]

    def test_split_multiline_type_preserved(self):
        """Multiline content inside type() parens is NOT split."""
        result = _split_actions("type(line1\nline2) & click(100, 200)")
        assert result == ["type(line1\nline2)", "click(100, 200)"]


class TestParseAction:
    """Test _parse_action function."""

    @pytest.mark.parametrize(
        "action_text,expected_type,expected_arg",
        [
            ("click(100, 200)", ActionType.CLICK, "100, 200"),
            ("left_double(100, 200)", ActionType.LEFT_DOUBLE, "100, 200"),
            ("left_triple(100, 200)", ActionType.LEFT_TRIPLE, "100, 200"),
            ("right_single(100, 200)", ActionType.RIGHT_SINGLE, "100, 200"),
            ("drag(100, 100, 500, 500)", ActionType.DRAG, "100, 100, 500, 500"),
            ("type(hello world)", ActionType.TYPE, "hello world"),
            ("wait()", ActionType.WAIT, ""),
            ("finish()", ActionType.FINISH, ""),
            ("fail()", ActionType.FAIL, ""),
        ],
    )
    def test_parse_basic_actions(self, action_text, expected_type, expected_arg):
        action = _parse_action(action_text)
        assert action is not None
        assert action.type == expected_type
        assert action.argument == expected_arg
        assert action.count == 1

    def test_parse_hotkey_with_count(self):
        action = _parse_action("hotkey(ctrl+c, 3)")
        assert action is not None
        assert action.type == ActionType.HOTKEY
        assert action.argument == "ctrl+c"
        assert action.count == 3

    def test_parse_hotkey_without_count(self):
        action = _parse_action("hotkey(ctrl+c)")
        assert action is not None
        assert action.type == ActionType.HOTKEY
        assert action.argument == "ctrl+c"
        assert action.count == 1

    def test_parse_scroll_with_count(self):
        action = _parse_action("scroll(500, 300, up, 5)")
        assert action is not None
        assert action.type == ActionType.SCROLL
        assert action.argument == "500,300,up"
        assert action.count == 5

    def test_parse_scroll_without_count(self):
        action = _parse_action("scroll(500, 300, down)")
        assert action is not None
        assert action.type == ActionType.SCROLL
        assert action.argument == "500, 300, down"
        assert action.count == 1

    def test_parse_invalid_action_type(self):
        action = _parse_action("invalid_action(123)")
        assert action is None

    def test_parse_malformed_syntax_no_parens(self):
        action = _parse_action("click 100, 200")
        assert action is None

    def test_parse_empty_string(self):
        action = _parse_action("")
        assert action is None

    def test_parse_uppercase_action(self):
        action = _parse_action("CLICK(100, 200)")
        assert action is not None
        assert action.type == ActionType.CLICK

    def test_parse_scroll_invalid_count_defaults_to_one(self):
        action = _parse_action("scroll(500, 300, up, abc)")
        assert action is not None
        assert action.count == 1

    def test_parse_hotkey_invalid_count_defaults_to_one(self):
        action = _parse_action("hotkey(ctrl+c, abc)")
        assert action is not None
        assert action.count == 1

    def test_parse_type_with_multiline_content(self):
        action = _parse_action("type(first line\nsecond line\nthird line)")
        assert action is not None
        assert action.type == ActionType.TYPE
        assert action.argument == "first line\nsecond line\nthird line"


class TestEdgeCases:
    """Test edge cases and robustness."""

    def test_parse_extra_whitespace(self):
        raw = "  <|think_start|>  thinking  <|think_end|>  \n  <|action_start|>  click(100, 200)  <|action_end|>  "
        step = parse_raw_output(raw)

        assert step.reason == "thinking"
        assert len(step.actions) == 1

    def test_parse_type_with_special_characters(self):
        raw = "<|think_start|>Type special<|think_end|>\n<|action_start|>type(!@#$%^*())<|action_end|>"
        step = parse_raw_output(raw)

        assert len(step.actions) == 1
        assert step.actions[0].argument == "!@#$%^*()"

    def test_parse_type_with_spaces(self):
        raw = "<|think_start|>Type text<|think_end|>\n<|action_start|>type(hello world 123)<|action_end|>"
        step = parse_raw_output(raw)

        assert step.actions[0].argument == "hello world 123"

    @pytest.mark.parametrize(
        "action_text,expected_arg",
        [
            ("type( )", " "),
            ("type())", ")"),
            ("type(()", "("),
            ('type("hello")', '"hello"'),
            ("type(it's)", "it's"),
            ('type("reportMissingImports": "none")', '"reportMissingImports": "none"'),
            ('type(=TEXT(C2,"0000000"))', '=TEXT(C2,"0000000")'),
        ],
        ids=[
            "space-only",
            "right-paren",
            "left-paren",
            "double-quoted",
            "apostrophe",
            "json-config",
            "excel-formula",
        ],
    )
    def test_parse_type_preserves_content(self, action_text, expected_arg):
        """Parser preserves type() content: spaces, parens, quotes are literal."""
        action = _parse_action(action_text)
        assert action is not None
        assert action.type == ActionType.TYPE
        assert action.argument == expected_arg

    def test_returns_step_type(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>click(100, 200)<|action_end|>"
        step = parse_raw_output(raw)

        assert isinstance(step, Step)

    def test_multiple_finish_actions_stop_true(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>finish() & finish()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.stop is True
        assert len(step.actions) == 2

    def test_finish_with_other_actions(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>click(100, 200) & finish()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.stop is True
        assert len(step.actions) == 2

    def test_fail_with_other_actions(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>click(100, 200) & fail()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.stop is True
        assert len(step.actions) == 2
        assert step.actions[1].type == ActionType.FAIL

    def test_multiple_fail_actions_stop_true(self):
        raw = "<|think_start|>Test<|think_end|>\n<|action_start|>fail() & fail()<|action_end|>"
        step = parse_raw_output(raw)

        assert step.stop is True
        assert len(step.actions) == 2


class TestOutputMode:
    """Test output_mode parameter in parse_raw_output."""

    QWEN3_CLICK = (
        '<tool_call>\n{"name": "computer_use", '
        '"arguments": {"action": "left_click", "coordinate": [500, 300]}}\n</tool_call>'
    )
    LEGACY_CLICK = "<|think_start|>Click<|think_end|>\n<|action_start|>click(500, 300)<|action_end|>"

    def test_legacy_mode_parses_legacy(self):
        step = parse_raw_output(self.LEGACY_CLICK, output_mode="legacy")
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK

    def test_legacy_mode_ignores_qwen3(self):
        step = parse_raw_output(self.QWEN3_CLICK, output_mode="legacy")
        assert step.actions == []

    def test_qwen3_mode_parses_qwen3(self):
        step = parse_raw_output(self.QWEN3_CLICK, output_mode="qwen3")
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK

    def test_qwen3_mode_click(self):
        raw = (
            '<think>reasoning</think>\nAction: click button\n'
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "left_click", "coordinate": [100, 200]}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert step.reason == "reasoning"
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK
        assert step.actions[0].argument == "100, 200"

    def test_qwen3_mode_terminate_success(self):
        raw = (
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "terminate", "status": "success"}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.FINISH
        assert step.stop is True

    def test_qwen3_mode_terminate_failure(self):
        raw = (
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "terminate", "status": "failure"}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert step.actions[0].type == ActionType.FAIL
        assert step.stop is True

    def test_qwen3_mode_mouse_move(self):
        raw = (
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "mouse_move", "coordinate": [200, 100]}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert step.actions[0].type == ActionType.MOUSE_MOVE

    def test_qwen3_mode_press_click(self):
        raw = (
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "press_click", "keys": ["ctrl"], '
            '"click_type": "left_click", "coordinate": [500, 300]}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert step.actions[0].type == ActionType.PRESS_CLICK
        assert "ctrl" in step.actions[0].argument

    def test_qwen3_mode_raw_arguments_populated(self):
        """Qwen3-VL parsed actions should have raw_arguments filled."""
        raw = (
            '<tool_call>\n{"name": "computer_use", '
            '"arguments": {"action": "left_click", "coordinate": [500, 300]}}\n</tool_call>'
        )
        step = parse_raw_output(raw, output_mode="qwen3")
        assert len(step.actions) == 1
        assert step.actions[0].raw_arguments is not None
        assert step.actions[0].raw_arguments["coordinate"] == [500, 300]

    def test_qwen3_mode_raw_arguments_all_action_types(self):
        """All Qwen3-VL action types should populate raw_arguments."""
        cases = [
            ("left_click", {"action": "left_click", "coordinate": [100, 200]}),
            ("right_click", {"action": "right_click", "coordinate": [100, 200]}),
            ("double_click", {"action": "double_click", "coordinate": [100, 200]}),
            ("triple_click", {"action": "triple_click", "coordinate": [100, 200]}),
            ("mouse_move", {"action": "mouse_move", "coordinate": [100, 200]}),
            ("key", {"action": "key", "keys": ["ctrl", "c"]}),
            ("type", {"action": "type", "text": "hello"}),
            ("scroll", {"action": "scroll", "coordinate": [500, 300], "direction": "up"}),
            ("wait", {"action": "wait", "time": 2.0}),
            ("terminate", {"action": "terminate", "status": "success"}),
            ("left_click_drag", {"action": "left_click_drag", "start_coordinate": [100, 100], "coordinate": [500, 300]}),
            ("press_click", {"action": "press_click", "keys": ["ctrl"], "click_type": "left_click", "coordinate": [500, 300]}),
        ]
        import json
        for action_name, arguments in cases:
            raw = (
                f'<tool_call>\n{json.dumps({"name": "computer_use", "arguments": arguments})}\n</tool_call>'
            )
            step = parse_raw_output(raw, output_mode="qwen3")
            assert len(step.actions) >= 1, f"No actions parsed for {action_name}"
            for a in step.actions:
                assert a.raw_arguments is not None, f"raw_arguments is None for {action_name}"

    def test_legacy_mode_no_raw_arguments(self):
        """Legacy-parsed actions should have raw_arguments=None."""
        raw = "<|think_start|>Click<|think_end|>\n<|action_start|>click(500, 300)<|action_end|>"
        step = parse_raw_output(raw, output_mode="legacy")
        assert len(step.actions) == 1
        assert step.actions[0].raw_arguments is None

    def test_qwen3_mode_malformed_json(self):
        raw = "<tool_call>\nnot valid json\n</tool_call>"
        step = parse_raw_output(raw, output_mode="qwen3")
        assert step.actions == []

    def test_auto_mode_detects_qwen3(self):
        step = parse_raw_output(self.QWEN3_CLICK, output_mode="auto")
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK

    def test_auto_mode_falls_back_to_legacy(self):
        step = parse_raw_output(self.LEGACY_CLICK, output_mode="auto")
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK

    def test_default_is_legacy(self):
        step = parse_raw_output(self.LEGACY_CLICK)
        assert len(step.actions) == 1
        assert step.actions[0].type == ActionType.CLICK


class TestPromptMode:
    """Test output_mode parameter in build_prompt."""

    def test_legacy_prompt(self):
        prompt = build_prompt("Open Firefox", output_mode="legacy")
        assert "<|think_start|>" in prompt
        assert "Open Firefox" in prompt

    def test_qwen3_prompt(self):
        prompt = build_prompt("Open Firefox", output_mode="qwen3")
        assert "Instruction: Open Firefox" in prompt
        assert "<|think_start|>" not in prompt

    def test_default_is_legacy(self):
        prompt = build_prompt("Open Firefox")
        assert "<|think_start|>" in prompt
