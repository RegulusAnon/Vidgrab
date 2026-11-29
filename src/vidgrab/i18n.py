"""Server-side translations (Portuguese and English) for user-facing messages."""

from __future__ import annotations

from vidgrab.errors import ErrorCode

SUPPORTED_LANGS = ("pt", "en")

MESSAGES: dict[str, dict[str, str]] = {
    "pt": {
        ErrorCode.INVALID_URL: "Link inválido. Verifique se você copiou o endereço completo (começando com http:// ou https://).",
        ErrorCode.BLOCKED_URL: "Este endereço não é permitido (rede local/privada).",
        ErrorCode.UNSUPPORTED: "Este site ou link não é suportado.",
        ErrorCode.PRIVATE: "Este conteúdo é privado e não pode ser baixado.",
        ErrorCode.GEO_BLOCKED: "Este conteúdo está bloqueado na região do servidor (geo-bloqueio).",
        ErrorCode.LOGIN_REQUIRED: "Este conteúdo exige login. Configure um arquivo de cookies (veja o README).",
        ErrorCode.AGE_RESTRICTED: "A plataforma exige login para confirmar a idade. Configure um arquivo de cookies (veja o README).",
        ErrorCode.BOT_CHECK: "A plataforma pediu verificação anti-robô. Tente mais tarde ou configure cookies.",
        ErrorCode.UNAVAILABLE: "Vídeo indisponível: ele pode ter sido removido ou o link está incorreto.",
        ErrorCode.COPYRIGHT: "Este conteúdo foi bloqueado por direitos autorais.",
        ErrorCode.DRM: "Este conteúdo é protegido por DRM e não pode ser baixado.",
        ErrorCode.LIVE: "Transmissões ao vivo e estreias agendadas não são suportadas. Tente quando terminar.",
        ErrorCode.NO_MEDIA: "Nenhum vídeo ou mídia foi encontrado neste link.",
        ErrorCode.FORMAT_UNAVAILABLE: "A qualidade escolhida não está disponível. Tente “Melhor”.",
        ErrorCode.TOO_LARGE: "O arquivo excede o tamanho máximo permitido ({limit}).",
        ErrorCode.TOO_LONG: "O vídeo excede a duração máxima permitida ({limit}).",
        ErrorCode.UPSTREAM_RATE_LIMITED: "A plataforma limitou as requisições do servidor. Tente novamente em alguns minutos.",
        ErrorCode.NETWORK: "Erro de rede ao acessar a plataforma. Tente novamente.",
        ErrorCode.FFMPEG_MISSING: "O ffmpeg não está instalado no servidor (necessário para juntar áudio/vídeo e converter).",
        ErrorCode.ADULT_CONFIRMATION_REQUIRED: "Conteúdo adulto: confirme que você tem 18 anos ou mais para continuar.",
        ErrorCode.ADULT_DISABLED: "Conteúdo adulto está desativado nesta instância.",
        ErrorCode.PLAYLISTS_DISABLED: "Download de playlists está desativado nesta instância.",
        ErrorCode.RATE_LIMITED: "Muitas requisições. Aguarde {retry_after}s e tente novamente.",
        ErrorCode.QUEUE_FULL: "A fila do servidor está cheia. Tente novamente em instantes.",
        ErrorCode.TOO_MANY_ACTIVE: "Você já tem {limit} downloads em andamento. Aguarde terminarem.",
        ErrorCode.DISK_FULL: "O servidor está sem espaço em disco no momento. Tente mais tarde.",
        ErrorCode.TOO_MANY_URLS: "Envie no máximo {limit} links por vez.",
        ErrorCode.UNAUTHORIZED: "Token de acesso ausente ou inválido.",
        ErrorCode.NOT_FOUND: "Download não encontrado.",
        ErrorCode.EXPIRED: "O arquivo expirou e foi removido do servidor. Baixe novamente.",
        ErrorCode.CANCELLED: "Download cancelado.",
        ErrorCode.UNKNOWN: "Ocorreu um erro inesperado.",
        "partial": "{failed} de {total} itens falharam.",
    },
    "en": {
        ErrorCode.INVALID_URL: "Invalid link. Make sure you copied the full address (starting with http:// or https://).",
        ErrorCode.BLOCKED_URL: "This address is not allowed (local/private network).",
        ErrorCode.UNSUPPORTED: "This site or link is not supported.",
        ErrorCode.PRIVATE: "This content is private and cannot be downloaded.",
        ErrorCode.GEO_BLOCKED: "This content is blocked in the server's region (geo-blocked).",
        ErrorCode.LOGIN_REQUIRED: "This content requires login. Configure a cookies file (see README).",
        ErrorCode.AGE_RESTRICTED: "The platform requires login to verify age. Configure a cookies file (see README).",
        ErrorCode.BOT_CHECK: "The platform asked for a bot check. Try again later or configure cookies.",
        ErrorCode.UNAVAILABLE: "Video unavailable: it may have been removed or the link is wrong.",
        ErrorCode.COPYRIGHT: "This content was blocked due to a copyright claim.",
        ErrorCode.DRM: "This content is DRM-protected and cannot be downloaded.",
        ErrorCode.LIVE: "Live streams and scheduled premieres are not supported. Try again after it ends.",
        ErrorCode.NO_MEDIA: "No video or media was found at this link.",
        ErrorCode.FORMAT_UNAVAILABLE: "The selected quality is not available. Try “Best”.",
        ErrorCode.TOO_LARGE: "The file exceeds the maximum allowed size ({limit}).",
        ErrorCode.TOO_LONG: "The video exceeds the maximum allowed duration ({limit}).",
        ErrorCode.UPSTREAM_RATE_LIMITED: "The platform is rate-limiting this server. Try again in a few minutes.",
        ErrorCode.NETWORK: "Network error while contacting the platform. Please try again.",
        ErrorCode.FFMPEG_MISSING: "ffmpeg is not installed on the server (required to merge audio/video and convert).",
        ErrorCode.ADULT_CONFIRMATION_REQUIRED: "Adult content: confirm you are 18 or older to continue.",
        ErrorCode.ADULT_DISABLED: "Adult content is disabled on this instance.",
        ErrorCode.PLAYLISTS_DISABLED: "Playlist downloads are disabled on this instance.",
        ErrorCode.RATE_LIMITED: "Too many requests. Wait {retry_after}s and try again.",
        ErrorCode.QUEUE_FULL: "The server queue is full. Please try again shortly.",
        ErrorCode.TOO_MANY_ACTIVE: "You already have {limit} downloads in progress. Wait for them to finish.",
        ErrorCode.DISK_FULL: "The server is out of disk space right now. Try again later.",
        ErrorCode.TOO_MANY_URLS: "Send at most {limit} links at a time.",
        ErrorCode.UNAUTHORIZED: "Missing or invalid access token.",
        ErrorCode.NOT_FOUND: "Download not found.",
        ErrorCode.EXPIRED: "The file expired and was removed from the server. Download it again.",
        ErrorCode.CANCELLED: "Download cancelled.",
        ErrorCode.UNKNOWN: "An unexpected error occurred.",
        "partial": "{failed} of {total} items failed.",
    },
}


def normalize_lang(lang: str | None, default: str = "pt") -> str:
    """Return ``"pt"`` or ``"en"`` from a code such as ``"pt-BR"`` or an Accept-Language header."""
    if lang:
        for part in lang.split(","):
            code = part.split(";")[0].strip().lower()[:2]
            if code in SUPPORTED_LANGS:
                return code
    return default if default in SUPPORTED_LANGS else "pt"


def translate(key: ErrorCode | str, lang: str = "pt", **params: object) -> str:
    """Translate an error code (or message key), formatting ``{placeholders}`` when given."""
    table = MESSAGES.get(lang, MESSAGES["pt"])
    template = table.get(key) or MESSAGES["en"].get(key) or str(key)
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        # Missing params: drop the placeholder text rather than crashing.
        return template.replace(" ({limit})", "").replace("{retry_after}", "?").replace("{limit}", "?")


def human_size(num: float | None) -> str:
    if not num:
        return "?"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def human_duration(seconds: float | None) -> str:
    if not seconds:
        return "?"
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
