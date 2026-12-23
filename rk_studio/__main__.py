import sys

arguments = sys.argv[1:]
if arguments in ([], ["--simulation"]):
    from .ui.app import main

    sys.exit(main(simulation=bool(arguments)))

from .cli import main as cli  # noqa: E402 - la ligne de commande se passe de l'interface

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")
sys.exit(cli())
