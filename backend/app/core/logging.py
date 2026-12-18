import logging
import sys


class RedactedFormatter(logging.Formatter):
    """Redact configured values after formatting, including exception messages."""
    def __init__(self, values):
        super().__init__("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        self.values = sorted({v for v in values if v}, key=len, reverse=True)

    def format(self, record):
        text = super().format(record)
        for value in self.values:
            text = text.replace(value, "[redacted]")
        return text


def configure_logging(level: str = "INFO") -> None:
    from app.core.config import get_settings

    settings = get_settings()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactedFormatter((
        settings.SUPABASE_ANON_KEY, settings.SUPABASE_SERVICE_ROLE_KEY,
        settings.SUPABASE_JWT_SECRET, settings.HINDSIGHT_API_KEY, settings.GROQ_API_KEY,
        settings.BREVO_API_KEY,
    )))

    log_level = getattr(logging, level.upper(), logging.INFO)
    for name in ("httpx", "httpcore", "supabase", "groq", "hindsight_client"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.basicConfig(
        level=log_level,
        handlers=[handler],
        force=True,
    )
