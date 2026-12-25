"""Point d'entrée du programme Windows : ouvre seulement la fenêtre."""

import sys

from rk_gifboard.startup import BACKGROUND
from rk_gifboard.ui.app import main

arguments = sys.argv[1:]
# Un fichier glissé sur l'icône du programme arrive comme argument.
files = [a for a in arguments if not a.startswith("--")]
sys.exit(
    main(
        simulation="--simulation" in arguments,
        file=files[0] if files else None,
        background=BACKGROUND in arguments,
    )
)
