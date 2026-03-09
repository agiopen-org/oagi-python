# -----------------------------------------------------------------------------
#  Copyright (c) OpenAGI Foundation
#  All rights reserved.
#
#  This file is part of the official API project.
#  Licensed under the MIT License.
# -----------------------------------------------------------------------------

instruction_template = """You are a Desktop Agent completing computer use tasks from a user instruction.

Every step, you will look at the screenshot and output the desired actions in a format as:

<|think_start|> brief description of your intent and reasoning <|think_end|>
<|action_start|> one of the allowed actions as below <|action_end|>

In the action field, you have the following action formats:
1. click(x, y) # left-click at the position (x, y), where x and y are integers normalized between 0 and 1000
2. left_double(x, y) # left-double-click at the position (x, y), where x and y are integers normalized between 0 and 1000
3. left_triple(x, y) # left-triple-click at the position (x, y), where x and y are integers normalized between 0 and 1000
4. right_single(x, y) # right-click at the position (x, y), where x and y are integers normalized between 0 and 1000
5. drag(x1, y1, x2, y2) # drag the mouse from (x1, y1) to (x2, y2) to select or move contents, where x1, y1, x2, y2 are integers normalized between 0 and 1000
6. hotkey(key, c) # press the key for c times
7. type(text) # type a text string on the keyboard
8. scroll(x, y, direction, c) # scroll the mouse at position (x, y) in the direction of up or down for c times, where x and y are integers normalized between 0 and 1000
9. wait() # wait for a while
10. finish() # indicate the task is finished
11. fail() # indicate the task is infeasible

Directly output the text beginning with <|think_start|>, no additional text is needed for this scenario.

The user instruction is:
{instruction}
"""


def build_prompt(
    task_description: str,
    output_mode: str = "legacy",
) -> str:
    """Build the instruction prompt.

    Args:
        task_description: The task description to include in the prompt
        output_mode: "legacy" (OAGI tag format) or "qwen3" (Qwen3-VL tool_call format)

    Returns:
        The formatted prompt string
    """
    if output_mode == "qwen3":
        return qwen3vl_build_prompt(task_description)
    return instruction_template.format(instruction=task_description)


# ============================================================================
# Qwen3-VL prompt builder
# ============================================================================

# Tool definition for Qwen3-VL tool calling.
# Passed to apply_chat_template(tools=[COMPUTER_USE_TOOL]) — the chat template
# auto-generates the "# Tools" system prompt from this dict.
COMPUTER_USE_TOOL = {
    "type": "function",
    "function": {
        "name_for_human": "computer_use",
        "name": "computer_use",
        "description": (
            "Use a mouse and keyboard to interact with a computer, and take screenshots.\n"
            "* This is an interface to a desktop GUI. You do not have access to a terminal or "
            "applications menu. You must click on desktop icons to start applications.\n"
            "* Some applications may take time to start or process actions, so you may need to wait "
            "and take successive screenshots to see the results of your actions. E.g. if you click on "
            "Firefox and a window doesn't open, try wait and taking another screenshot.\n"
            "* The screen's resolution is 1000x1000.\n"
            "* Whenever you intend to move the cursor to click on an element like an icon, you should "
            "consult a screenshot to determine the coordinates of the element before moving the cursor.\n"
            "* If you tried clicking on a program or link but it failed to load even after waiting, try "
            "adjusting your cursor position so that the tip of the cursor visually falls on the element "
            "that you want to click.\n"
            "* Make sure to click any buttons, links, icons, etc with the cursor tip in the center of "
            "the element. Don't click boxes on their edges unless asked."
        ),
        "parameters": {
            "properties": {
                "action": {
                    "description": (
                        "* `key`: Performs key down presses on the arguments passed in order, then "
                        "performs key releases in reverse order.\n"
                        "* `type`: Type a string of text on the keyboard.\n"
                        "* `mouse_move`: Move the cursor to a specified (x, y) pixel coordinate on the screen.\n"
                        "* `left_click`: Click the left mouse button at a specified (x, y) pixel coordinate on the screen.\n"
                        "* `left_click_drag`: Click and drag the cursor to a specified (x, y) pixel coordinate on the screen.\n"
                        "* `right_click`: Click the right mouse button at a specified (x, y) pixel coordinate on the screen.\n"
                        "* `double_click`: Double-click the left mouse button at a specified (x, y) pixel coordinate on the screen.\n"
                        "* `triple_click`: Triple-click the left mouse button at a specified (x, y) pixel coordinate on the screen.\n"
                        "* `press_click`: Press and hold a key, then perform a mouse click at a specified (x, y) pixel coordinate on the screen, then release the key.\n"
                        "* `scroll`: Performs a scroll of the mouse scroll wheel.\n"
                        "* `wait`: Wait specified seconds for the change to happen.\n"
                        "* `terminate`: Terminate the current task and report its completion status."
                    ),
                    "enum": [
                        "key", "type", "mouse_move", "left_click", "left_click_drag",
                        "right_click", "double_click", "triple_click", "press_click",
                        "scroll", "wait", "terminate",
                    ],
                    "type": "string",
                },
                "keys": {
                    "description": "Required only by `action=key` and `action=press_click`.",
                    "type": "array",
                },
                "text": {
                    "description": "Required only by `action=type`.",
                    "type": "string",
                },
                "coordinate": {
                    "description": "The x,y coordinates for mouse actions.",
                    "type": "array",
                },
                "count": {
                    "description": "The number of times to perform the action.",
                    "type": "number",
                },
                "click_type": {
                    "description": "The type of mouse click. Required only by `action=press_click`.",
                    "type": "string",
                    "enum": ["left_click", "right_click", "double_click", "triple_click"],
                },
                "time": {
                    "description": "The seconds to wait.",
                    "type": "number",
                },
                "status": {
                    "description": "The status of the task.",
                    "type": "string",
                    "enum": ["success", "failure"],
                },
            },
            "required": ["action"],
            "type": "object",
        },
        "args_format": "Format the arguments as a JSON object.",
    },
}

# Response format instructions, passed as system message content.
# The chat template places this BEFORE the auto-generated tools section.
QWEN3VL_RESPONSE_FORMAT = (
    "Response format for every step:\n"
    "1) Action: a short imperative describing what to do in the UI.\n"
    "2) A single <tool_call>...</tool_call> block containing only the JSON: "
    '{"name": <function-name>, "arguments": <args-json-object>}.\n\n'
    "Rules:\n"
    "- Output exactly in the order: Action, <tool_call>.\n"
    "- Be brief: one sentence for Action.\n"
    "- Do not output anything else outside those parts.\n"
    "- If finishing, use action=terminate in the tool call."
)

qwen3vl_instruction_template = (
    "Please generate the next move according to the UI screenshot, "
    "instruction and previous actions.\n\n"
    "Instruction: {instruction}\n\n"
    "Previous actions:\nNone"
)


def qwen3vl_build_prompt(task_description: str) -> str:
    """Build the user instruction for Qwen3-VL format.

    The tool definitions are injected by the chat template via the tools= parameter,
    not embedded in this prompt. This returns only the user instruction part.

    Args:
        task_description: Task instruction text.

    Returns:
        Formatted user instruction string.
    """
    return qwen3vl_instruction_template.format(instruction=task_description)
