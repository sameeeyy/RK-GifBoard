"""Point d'entrée du programme Windows : ouvre seulement la fenêtre."""

import sys

from rk_studio.ui.app import main

sys.exit(main(simulation="--simulation" in sys.argv[1:]))
