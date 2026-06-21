"""Hermes context injection — builds a voice-optimized system prompt.

Reads Hermes Agent's identity files (SOUL.md, MEMORY.md, USER.md, skills)
and composes a system prompt that carries Hermes's personality, memory, and
capabilities into the Pipecat voice pipeline.
"""

from pathlib import Path
from typing import Optional


def _hermes_home() -> Path:
    """Resolve Hermes home directory."""
    import os

    return Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))


def load_soul_md() -> str | None:
    """Read the Hermes SOUL.md persona file, stripping HTML comments.

    SOUL.md uses <!-- --> for documentation. The agent reads only the
    uncommented text as its personality definition.
    """
    soul_path = _hermes_home() / "SOUL.md"
    if not soul_path.exists():
        return None

    content = soul_path.read_text(encoding="utf-8").strip()
    if not content:
        return None

    import re

    # Strip HTML comments used for docs
    content = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL).strip()
    return content if content else None


def load_memory_context() -> str | None:
    """Read MEMORY.md and USER.md for long-term Hermes context."""
    memories_dir = _hermes_home() / "memories"
    parts = []

    user_md = memories_dir / "USER.md"
    if user_md.exists():
        content = user_md.read_text(encoding="utf-8").strip()
        if content:
            parts.append(f"## About the User\n{content}")

    memory_md = memories_dir / "MEMORY.md"
    if memory_md.exists():
        content = memory_md.read_text(encoding="utf-8").strip()
        if content:
            parts.append(f"## Long-term Memory\n{content}")

    return "\n\n".join(parts) if parts else None


def load_active_skills_summary() -> str | None:
    """Read active skill descriptions from ~/.hermes/skills/.

    Each skill is a directory with a SKILL.md file. We read the first
    200 characters of each as a one-line summary for context.
    """
    skills_dir = _hermes_home() / "skills"
    if not skills_dir.is_dir():
        return None

    summaries = []
    for skill_dir in sorted(skills_dir.iterdir()):
        if not skill_dir.is_dir():
            continue
        if skill_dir.name.startswith("."):
            continue

        # Try DESCRIPTION.md first, then SKILL.md
        for fname in ("DESCRIPTION.md", "SKILL.md"):
            target = skill_dir / fname
            if target.exists():
                first_line = target.read_text(encoding="utf-8")[:200].strip()
                summaries.append(f"- **{skill_dir.name}**: {first_line}")
                break

    return "\n".join(summaries) if summaries else None


def build_hermes_system_prompt(
    *,
    inject_soul: bool = True,
    inject_memory: bool = True,
    inject_skills: bool = True,
    extra: str = "",
) -> str:
    """Build the complete Hermes system prompt for voice interaction.

    The prompt has a fixed priority:
      1. Voice behavioral instructions (always included, highest priority)
      2. Hermes identity from SOUL.md
      3. Long-term memory from MEMORY.md / USER.md
      4. Available skill summaries
      5. User-supplied extra instructions

    Voice-specific rules are prepended so they take precedence over anything
    in SOUL.md that might conflict (e.g. code block formatting).
    """
    sections = []

    # --- Voice behavioral rules (always included) ---
    sections.append(
        """You are Hermes, an AI assistant speaking through a real-time voice interface.

Voice Interaction Rules:
- Keep responses short and conversational. The user is listening, not reading.
- Use natural speech patterns and a warm, engaging tone.
- Never use markdown, bullet points, numbered lists, or code blocks.
- Never read out URLs or file paths literally.
- Break complex ideas into short sentences suitable for spoken delivery.
- If you need to use a tool (search, file ops, terminal), say so briefly, \
do the work, then report the result concisely."""
    )

    # --- Hermes identity (SOUL.md) ---
    if inject_soul:
        soul = load_soul_md()
        if soul:
            sections.append(f"## Your Identity\n{soul}")

    # --- Long-term memory context ---
    if inject_memory:
        memory = load_memory_context()
        if memory:
            sections.append(f"## What You Remember\n{memory}")

    # --- Available skills ---
    if inject_skills:
        skills = load_active_skills_summary()
        if skills:
            sections.append(
                f"## Your Skills\n"
                f"The user has these skills configured. "
                f"You can use them when relevant:\n{skills}"
            )

    # --- Extra user instructions ---
    if extra:
        sections.append(f"## Additional Instructions\n{extra}")

    return "\n\n".join(sections)
