# -----------------------------------------------------------------------------
#  Copyright (c) OpenAGI Foundation
#  All rights reserved.
#
#  This file is part of the official API project.
#  Licensed under the MIT License.
# -----------------------------------------------------------------------------

import re
from typing import Literal

from ..types.models.action import Action, ActionType
from ..types.models.step import Step


def parse_raw_output(
    raw_output: str,
    output_mode: Literal["qwen3", "legacy", "auto"] = "legacy",
) -> Step:
    """Parse raw LLM output into structured Step format.

    Args:
        raw_output: Raw text output from the LLM
        output_mode: Output mode to use.
            - "legacy": OAGI tag format (<|think_start|>...<|action_start|>...)
            - "qwen3": Qwen3-VL JSON tool_call format (<tool_call>...</tool_call>)
            - "auto": Try qwen3 first, fall back to legacy

    Returns:
        Step object with parsed reasoning and actions
    """
    if output_mode == "qwen3":
        from .qwen3vl_parser import parse_qwen3vl_output
        return parse_qwen3vl_output(raw_output)

    if output_mode == "auto":
        # Try qwen3 format first (look for <tool_call> marker)
        if "<tool_call>" in raw_output:
            from .qwen3vl_parser import parse_qwen3vl_output
            return parse_qwen3vl_output(raw_output)
        # Fall back to legacy
        return _parse_legacy_output(raw_output)

    # Default: legacy
    return _parse_legacy_output(raw_output)


def _parse_legacy_output(raw_output: str) -> Step:
    """Parse legacy OAGI tag format output.

    Expected format:
    <|think_start|> reasoning text <|think_end|>
    <|action_start|> action1(args) & action2(args) & ... <|action_end|>
    """
    # Extract reasoning/thinking
    think_pattern = r"<\|think_start\|>(.*?)<\|think_end\|>"
    think_match = re.search(think_pattern, raw_output, re.DOTALL)
    reason = think_match.group(1).strip() if think_match else ""

    # Extract action block
    action_pattern = r"<\|action_start\|>(.*?)<\|action_end\|>"
    action_match = re.search(action_pattern, raw_output, re.DOTALL)

    actions: list[Action] = []
    stop = False

    if action_match:
        action_block = action_match.group(1).strip()
        action_texts = _split_actions(action_block)

        for action_text in action_texts:
            parsed_action = _parse_action(action_text.strip())
            if parsed_action:
                actions.append(parsed_action)
                if parsed_action.type in (ActionType.FINISH, ActionType.FAIL):
                    stop = True

    return Step(reason=reason, actions=actions, stop=stop)


def _split_actions(action_block: str) -> list[str]:
    """Split action block by & separator, but only when & is outside parentheses.

    Note: This parser does NOT handle '&' inside quoted strings.
    E.g., type("a&b") would incorrectly split. The LLM should avoid
    this pattern by using alternative escape sequences.

    Args:
        action_block: String containing one or more actions separated by &

    Returns:
        List of individual action strings
    """
    actions: list[str] = []
    current_action: list[str] = []
    paren_level = 0

    for char in action_block:
        if char == "(":
            paren_level += 1
            current_action.append(char)
        elif char == ")":
            paren_level -= 1
            current_action.append(char)
        elif char == "&" and paren_level == 0:
            action_str = "".join(current_action).strip()
            if action_str:
                actions.append(action_str)
            current_action = []
        else:
            current_action.append(char)

    # Add the last action
    action_str = "".join(current_action).strip()
    if action_str:
        actions.append(action_str)

    return actions


def _parse_action(action_text: str) -> Action | None:
    """Parse individual action text into Action object.

    Expected formats:
    - click(x, y) # left-click at position
    - left_double(x, y) # left-double-click at position
    - left_triple(x, y) # left-triple-click at position
    - right_single(x, y) # right-click at position
    - drag(x1, y1, x2, y2) # drag from (x1, y1) to (x2, y2)
    - hotkey(key, c) # press key c times
    - type(text) # type text string
    - scroll(x, y, direction, c) # scroll at position
    - wait() # wait for a while
    - finish() # indicate task is finished
    - fail() # indicate task is infeasible

    Args:
        action_text: String representation of a single action

    Returns:
        Action object or None if parsing fails
    """
    # Match action format: action_type(arguments)
    # re.DOTALL allows '.' to match newlines for multiline type() content
    match = re.match(r"(\w+)\((.*)\)", action_text.strip(), re.DOTALL)
    if not match:
        return None

    action_type = match.group(1).lower()
    # Don't strip TYPE arguments — spaces, tabs etc. are valid content
    # (e.g. type( ) means "type a space"). Other action types are safe to strip.
    raw_arguments = match.group(2)
    arguments = (
        raw_arguments if action_type == ActionType.TYPE.value else raw_arguments.strip()
    )

    # Parse count from arguments for actions that support it
    count = 1

    # Validate and map action type to enum
    try:
        action_enum = ActionType(action_type)
    except ValueError:
        return None

    # Parse specific action types and extract count where applicable
    match action_enum:
        case ActionType.HOTKEY:
            # hotkey(key, c) - press key c times
            args = arguments.rsplit(",", 1)
            if len(args) >= 2 and args[1].strip():
                key = args[0].strip()
                try:
                    count = int(args[1].strip())
                except ValueError:
                    count = 1
            else:
                key = arguments.strip()
                count = 1
            arguments = key

        case ActionType.SCROLL:
            # scroll(x, y, direction, c) - scroll at position
            args = arguments.split(",")
            if len(args) >= 4:
                x = args[0].strip()
                y = args[1].strip()
                direction = args[2].strip()
                try:
                    count = int(args[3].strip())
                except (ValueError, IndexError):
                    count = 1
                # Reconstruct arguments without count
                arguments = f"{x},{y},{direction}"

        case _:
            # For other actions, use default count of 1
            pass

    return Action(type=action_enum, argument=arguments, count=count)
