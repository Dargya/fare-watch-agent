import sys

from agent.main import main

if __name__ == "__main__":
    # Windows consoles default to cp1252 and can't print emoji; force UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
