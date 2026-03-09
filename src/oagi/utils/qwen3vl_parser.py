# -----------------------------------------------------------------------------
#  Copyright (c) OpenAGI Foundation
#  All rights reserved.
#
#  This file is part of the official API project.
#  Licensed under the MIT License.
# -----------------------------------------------------------------------------

import json
import re

from oagi.types import Action, ActionType, Step

# Mapping from Qwen3-VL action names to OAGI ActionType
_QWEN3VL_ACTION_MAP = {
    "left_click": ActionType.CLICK,
    "right_click": ActionType.RIGHT_SINGLE,
    "double_click": ActionType.LEFT_DOUBLE,
    "triple_click": ActionType.LEFT_TRIPLE,
    "left_click_drag": ActionType.DRAG,
    "key": ActionType.HOTKEY,
    "type": ActionType.TYPE,
    "scroll": ActionType.SCROLL,
    "wait": ActionType.WAIT,
    "terminate": ActionType.FINISH,  # will check status for FAIL
    "mouse_move": ActionType.MOUSE_MOVE,
    "press_click": ActionType.PRESS_CLICK,
}


def _qwen3vl_action_to_oagi(action_name: str, arguments: dict) -> list[Action]:
    """Convert a Qwen3-VL action JSON to a list of OAGI Action objects.

    Some Qwen3-VL actions (e.g., press_click) decompose into multiple OAGI actions.

    Args:
        action_name: Qwen3-VL action name (e.g., 'left_click', 'key', 'type')
        arguments: JSON arguments dict from tool_call

    Returns:
        List of OAGI Action objects

    Raises:
        ValueError: If action_name is unknown
    """
    # Handle terminate with status
    if action_name == "terminate":
        status = arguments.get("status", "success")
        action_type = ActionType.FAIL if status == "failure" else ActionType.FINISH
        return [Action(type=action_type, argument="", raw_arguments=arguments)]

    action_type = _QWEN3VL_ACTION_MAP.get(action_name)
    if action_type is None:
        raise ValueError(f"Unknown Qwen3-VL action: {action_name}")

    # Build OAGI-compatible argument string
    if action_name in ("left_click", "right_click", "double_click", "triple_click"):
        coord = arguments.get("coordinate", [0, 0])
        argument = f"{coord[0]}, {coord[1]}"
        return [Action(type=action_type, argument=argument, raw_arguments=arguments)]

    if action_name == "mouse_move":
        coord = arguments.get("coordinate", [0, 0])
        argument = f"{coord[0]}, {coord[1]}"
        return [Action(type=ActionType.MOUSE_MOVE, argument=argument, raw_arguments=arguments)]

    if action_name == "left_click_drag":
        # Drag from start_coordinate to coordinate
        start_coord = arguments.get("start_coordinate", arguments.get("coordinate", [0, 0]))
        end_coord = arguments.get("coordinate", [0, 0])
        # If start_coordinate equals coordinate, it's likely the model only provided target
        if start_coord == end_coord:
            # Only target coordinate provided - use (0,0) as fallback start
            start_coord = [0, 0]
        argument = f"{start_coord[0]}, {start_coord[1]}, {end_coord[0]}, {end_coord[1]}"
        return [Action(type=action_type, argument=argument, raw_arguments=arguments)]

    if action_name == "key":
        keys = arguments.get("keys", [])
        argument = "+".join(keys)
        count = arguments.get("count", 1)
        return [Action(type=action_type, argument=argument, count=count, raw_arguments=arguments)]

    if action_name == "type":
        text = arguments.get("text", "")
        return [Action(type=ActionType.TYPE, argument=text, raw_arguments=arguments)]

    if action_name == "scroll":
        coord = arguments.get("coordinate", [0, 0])
        # Direction from arguments; Qwen3-VL scroll spec uses "direction" field
        # which maps to up/down/left/right, but OAGI only supports up/down
        direction = arguments.get("direction", "down")
        if direction not in ("up", "down"):
            direction = "down"  # fallback for unsupported directions
        count = arguments.get("count", 1)
        # OAGI scroll format: "x, y, direction" (3 parts), count on Action.count
        argument = f"{coord[0]}, {coord[1]}, {direction}"
        return [Action(type=action_type, argument=argument, count=count, raw_arguments=arguments)]

    if action_name == "wait":
        time_val = arguments.get("time", 1.0)
        return [Action(type=ActionType.WAIT, argument=str(time_val), raw_arguments=arguments)]

    if action_name == "press_click":
        # Modifier + click: encoded as single PRESS_CLICK action
        # Argument format: "modifier_keys;click_type;x, y"
        # Converter generates: keyDown(mod) → click(x,y) → keyUp(mod)
        keys = arguments.get("keys", [])
        click_type = arguments.get("click_type", "left_click")
        coord = arguments.get("coordinate", [0, 0])
        modifier_str = "+".join(keys)
        argument = f"{modifier_str};{click_type};{coord[0]}, {coord[1]}"
        return [Action(type=ActionType.PRESS_CLICK, argument=argument, raw_arguments=arguments)]

    raise ValueError(f"Unhandled Qwen3-VL action: {action_name}")


def parse_qwen3vl_output(raw_output: str) -> Step:
    """Parse Qwen3-VL model output with JSON tool_call format into OAGI Step.

    Expected format:
        <think>reasoning text</think>
        Action: brief description
        <tool_call>
        {"name": "computer_use", "arguments": {"action": "left_click", "coordinate": [500, 300]}}
        </tool_call>

    Args:
        raw_output: Raw text output from Qwen3-VL model.

    Returns:
        OAGI Step object with parsed reasoning and actions.
    """
    # Extract reasoning from <think>...</think>
    think_match = re.search(r"<think>(.*?)</think>", raw_output, re.DOTALL)
    reason = think_match.group(1).strip() if think_match else ""

    # Extract all tool_call blocks
    tool_call_pattern = r"<tool_call>\s*(.*?)\s*</tool_call>"
    tool_call_matches = re.findall(tool_call_pattern, raw_output, re.DOTALL)

    actions: list[Action] = []
    stop = False

    for tc_text in tool_call_matches:
        try:
            tc_json = json.loads(tc_text.strip())
        except json.JSONDecodeError:
            continue

        tool_name = tc_json.get("name", "")
        if tool_name != "computer_use":
            continue

        arguments = tc_json.get("arguments", {})
        action_name = arguments.get("action", "")

        try:
            oagi_actions = _qwen3vl_action_to_oagi(action_name, arguments)
            actions.extend(oagi_actions)
            for a in oagi_actions:
                if a.type in (ActionType.FINISH, ActionType.FAIL):
                    stop = True
        except ValueError:
            continue

    return Step(reason=reason, actions=actions, stop=stop)
