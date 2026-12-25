"""Capability declarations shared by the CLI, installer and local inspector."""

HOSTS = {
    "codex": "Codex",
    "claude": "Claude Code",
    "gemini": "Gemini CLI",
    "deepseek": "DeepSeek Harness",
    "doubao": "Doubao",
    "workbuddy": "WorkBuddy",
}

PROJECT_CONFIGS = {
    "codex": ".codex/hooks.json",
    "claude": ".claude/settings.local.json",
    "gemini": ".gemini/settings.json",
    "workbuddy": ".codebuddy/settings.local.json",  # WorkBuddy Code CLI
}

EVENTS = {
    "codex": ("SessionStart", "UserPromptSubmit"),
    "claude": ("SessionStart", "UserPromptSubmit"),
    "gemini": ("SessionStart", "BeforeAgent", "PreCompress"),
    "deepseek": ("SessionStart", "UserPromptSubmit"),  # native adapter normalizes events
    "doubao": ("UserPromptSubmit",),  # personal plugin, recording only
    "workbuddy": ("SessionStart", "UserPromptSubmit"),
}

PACKAGED = ("deepseek", "doubao", "workbuddy")
