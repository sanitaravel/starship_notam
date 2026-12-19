"""Message sent to a group once the bot is connected to it."""


def format_chat_connected() -> str:
    """Return the Russian confirmation that news will be posted to the group."""
    return (
        "✅ <b>Бот подключён</b>\n\n"
        "Сюда будут приходить новости о Starship: NOTAM, перекрытия у Starbase, "
        "документы FAA и FCC и морские предупреждения."
    )
