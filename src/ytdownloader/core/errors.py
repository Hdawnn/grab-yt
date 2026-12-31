"""Messages d'erreur compréhensibles, avec l'action à mener."""

from __future__ import annotations

import re

_RULES: tuple[tuple[str, str], ...] = (
    (
        r"not a bot|HTTP Error 429|Too Many Requests",
        "YouTube limite ta connexion. Attends un peu, ou choisis ton navigateur dans "
        "Réglages > Cookies.",
    ),
    (
        r"confirm your age|age.restricted|inappropriate for some users",
        "Vidéo soumise à une limite d'âge : choisis un navigateur connecté dans "
        "Réglages > Cookies.",
    ),
    (
        r"members.only|join this channel",
        "Vidéo réservée aux membres de la chaîne : choisis un navigateur connecté dans "
        "Réglages > Cookies.",
    ),
    (r"private video|video is private", "Vidéo privée : ton compte doit y avoir accès."),
    (r"DRM", "Contenu protégé par DRM : le téléchargement est impossible."),
    (
        r"not (made this video )?available in your country|geo.?restrict",
        "Vidéo indisponible dans ton pays.",
    ),
    (r"premieres in|live event will begin", "La diffusion n'a pas encore commencé."),
    (
        r"could not (find|copy).*cookies|failed to decrypt|cookies? database",
        "Cookies illisibles : ferme le navigateur, ou utilise Firefox ou un fichier de cookies.",
    ),
    (r"No space left|not enough space|Errno 28", "Espace disque insuffisant."),
    (r"Permission denied|Errno 13", "Écriture refusée dans le dossier de destination."),
    (r"Unsupported URL|is not a valid URL", "Cette adresse n'est pas prise en charge."),
    (
        r"video (is )?(unavailable|not available|has been removed)|no longer available"
        r"|HTTP Error 404",
        "Vidéo introuvable ou supprimée.",
    ),
    (
        r"Failed to resolve|name resolution|getaddrinfo|Network is unreachable|timed out"
        r"|Connection (refused|reset)",
        "Connexion impossible : vérifie ton accès à Internet.",
    ),
    (
        r"Requested format is not available|nsig|signature extraction|HTTP Error 403",
        "YouTube a refusé le flux. Mets à jour les outils dans Réglages, puis réessaie.",
    ),
)


def explain(raw: str) -> str:
    for pattern, message in _RULES:
        if re.search(pattern, raw, re.IGNORECASE):
            return message
    first_line = re.sub(r"^\[[^\]]+\]\s*", "", raw.strip().split("\n")[0])
    return first_line[:200] or "Échec inattendu. Consulte les détails."
