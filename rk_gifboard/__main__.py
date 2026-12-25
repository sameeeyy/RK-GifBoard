import sys

from .startup import BACKGROUND

arguments = sys.argv[1:]
if set(arguments) <= {"--simulation", BACKGROUND}:
    from .ui.app import main

    sys.exit(main(simulation="--simulation" in arguments, background=BACKGROUND in arguments))

from .cli import main as cli  # noqa: E402 - la ligne de commande se passe de l'interface

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")
sys.exit(cli())
