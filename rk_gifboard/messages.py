"""Textes montrés à l'utilisateur, communs à la fenêtre et à la ligne de commande."""

from .protocol.discovery import Selection

RK_RUNNING = "Fermez d'abord le logiciel RK (DeviceDriver.exe)."

FAILURES = {
    "timeout": "Le clavier n'a pas répondu à temps. L'envoi est arrêté.",
    "rejected": "Le clavier a refusé les données. L'envoi est arrêté.",
    "unplugged": "La liaison avec le clavier est coupée (câble débranché ?). L'envoi est arrêté.",
    "open": "Impossible d'ouvrir le clavier (débranché, ou utilisé par un autre programme ?). Rien n'a été envoyé.",
    "changed": "Le clavier n'est plus le même qu'au moment du clic. Rien n'a été envoyé.",
    "rk_running": f"{RK_RUNNING} Rien n'a été envoyé.",
    "lighting": "L'éclairage n'a pas libéré le clavier. Rien n'a été envoyé.",
    "internal": "Une erreur imprévue a arrêté l'envoi. Débranchez puis rebranchez le clavier avant de réessayer.",
}

# Pourquoi l'éclairage allumé n'anime pas les touches. Le moteur réessaie seul.
LIGHTING = {
    "rk_running": "Le logiciel RK est ouvert. Fermez-le et l'animation démarrera.",
    "unknown_version": "Version du clavier jamais essayée : l'animation est refusée.",
    "wireless_only": "Clavier vu en sans fil seulement. Branchez le câble USB.",
    "absent": "Clavier non trouvé. Branchez le S98 avec son câble USB.",
    "unsupported": "L'appareil branché n'est pas pris en charge.",
    "open": "Clavier inaccessible : débranché, ou pris par un autre programme.",
    "paused": "En pause pendant un envoi au clavier.",
}

LIGHTING_ERROR = "L'éclairage s'est arrêté à cause d'une erreur imprévue. Rallumez-le."

KEYS_REFUSED = "Windows refuse la lecture des touches : cliquez sur le clavier dessiné pour voir l'effet."

NETWORK_FILE = "Ce fichier est sur le réseau : ouvrez-le depuis la fenêtre."


def describe(selection: Selection) -> str:
    match selection.status:
        case "ready":
            return f"S98 français branché en USB, version {selection.device.version:04X} : prêt."
        case "unknown_version":
            return f"S98 branché en USB, mais version inconnue ({selection.device.version:04X}, attendu 7017)."
        case "wireless_only":
            return "Clavier vu en sans fil seulement. L'écran demande le câble USB."
        case "absent":
            return "Aucun clavier Royal Kludge trouvé. Branchez le S98 avec son câble USB."
        case "unsupported":
            return "Un appareil proche a été trouvé, mais il n'est pas pris en charge."


def duration(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    return f"{minutes} min {rest:02}" if rest else f"{minutes} min"
