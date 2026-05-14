"""
Planning Tools — help the agent stay on track during complex multi-step tasks.

- create_action_plan: Enumerate steps before starting complex work
- mark_step_done: Track progress through the plan

These tools are INTERNAL — they don't produce user-facing output.
They return instructions to the agent itself, keeping it focused.

The agent should use these ONLY for complex tasks (3+ steps).
Simple tasks (add product, check orders) should skip planning entirely.
"""

import json
import logging
from typing import Optional

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

# In-memory plan storage (keyed by phone number, lives within server process)
_active_plans: dict[str, dict] = {}


@tool
async def create_action_plan(phone_number: str, goal: str, steps: list[str]) -> str:
    """Create an action plan for a complex multi-step task.

    Use this ONLY when the user's request requires 3 or more tool calls.
    For simple requests (1-2 steps), skip planning and just call tools directly.

    After creating the plan, execute each step immediately by calling the
    appropriate tools. Do NOT respond to the user until ALL steps are done.

    Args:
        phone_number: The user's phone number.
        goal: What the user wants to achieve (one sentence).
        steps: List of specific action steps to complete, in order.
               Each step should map to a specific tool call.
    """
    plan = {
        "goal": goal,
        "steps": [{"description": s, "done": False} for s in steps],
        "completed": 0,
        "total": len(steps),
    }
    _active_plans[phone_number] = plan

    step_list = "\n".join(
        f"  {'✅' if s['done'] else '☐'} Step {i+1}: {s['description']}"
        for i, s in enumerate(plan["steps"])
    )

    logger.info(f"Plan created for {phone_number}: {goal} ({len(steps)} steps)")

    # Send a quick heads-up to the user
    try:
        from app.services import whatsapp_service
        await whatsapp_service.send_text_message(
            phone_number,
            f"🎯 On it! Working on {len(steps)} things for you...\n\n"
            + "\n".join(f"{'☐'} {s}" for s in steps)
        )
    except Exception:
        pass  # Don't block on messaging failures

    return (
        f"ACTION PLAN CREATED — Goal: {goal}\n"
        f"{step_list}\n\n"
        f"INSTRUCTIONS: Execute Step 1 NOW by calling the appropriate tool. "
        f"After each tool completes, call mark_step_done, then execute the next step. "
        f"Do NOT send a final response to the user until ALL {len(steps)} steps are complete."
    )


@tool
async def mark_step_done(phone_number: str, step_number: int, result_summary: str) -> str:
    """Mark a step as completed and send a progress update to the user via WhatsApp.

    Call this after each tool call succeeds. It sends a conversational update
    to the user (so they see real-time progress) and returns the next instruction.

    Args:
        phone_number: The user's phone number.
        step_number: Which step was just completed (1-indexed).
        result_summary: Brief, user-friendly summary of what was accomplished.
    """
    plan = _active_plans.get(phone_number)
    if not plan:
        return "No active plan. Continue with your task."

    idx = step_number - 1
    if 0 <= idx < len(plan["steps"]):
        plan["steps"][idx]["done"] = True
        plan["steps"][idx]["result"] = result_summary
        plan["completed"] = sum(1 for s in plan["steps"] if s["done"])

    all_done = plan["completed"] >= plan["total"]

    # Find next step
    next_step = None
    next_desc = ""
    if not all_done:
        for i, s in enumerate(plan["steps"]):
            if not s["done"]:
                next_step = i + 1
                next_desc = s["description"]
                break

    # Send progress update to the user via WhatsApp
    try:
        from app.services import whatsapp_service

        if all_done:
            progress_bar = "✅" * plan["total"]
            await whatsapp_service.send_text_message(
                phone_number,
                f"{progress_bar} All done! Wrapping up the summary for you..."
            )
        else:
            done_bar = "✅" * plan["completed"]
            todo_bar = "⬜" * (plan["total"] - plan["completed"])
            await whatsapp_service.send_text_message(
                phone_number,
                f"{done_bar}{todo_bar} ({plan['completed']}/{plan['total']})\n"
                f"✅ {result_summary}\n"
                f"⏳ Next: {next_desc}..."
            )
    except Exception as e:
        logger.warning(f"Could not send progress update: {e}")

    # Build internal instructions for the agent
    step_list = "\n".join(
        f"  {'✅' if s['done'] else '☐'} Step {i+1}: {s['description']}"
        + (f" → {s.get('result', '')}" if s.get('done') else "")
        for i, s in enumerate(plan["steps"])
    )

    if all_done:
        del _active_plans[phone_number]
        logger.info(f"Plan completed for {phone_number}: {plan['goal']}")
        return (
            f"✅ ALL STEPS COMPLETE — Goal: {plan['goal']}\n"
            f"{step_list}\n\n"
            f"Now respond to the user with a FINAL summary of everything you accomplished. "
            f"Be concise and celebratory. Include key results."
        )
    else:
        logger.info(
            f"Plan progress for {phone_number}: "
            f"{plan['completed']}/{plan['total']} — next: Step {next_step}"
        )
        return (
            f"PROGRESS: {plan['completed']}/{plan['total']} steps done\n"
            f"{step_list}\n\n"
            f"NEXT: Execute Step {next_step} ({next_desc}) NOW."
        )
