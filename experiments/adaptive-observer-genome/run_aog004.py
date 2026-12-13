from pathlib import Path
from aog004 import main

if __name__ == "__main__":
    output = Path(__file__).parent / "results" / "aog004.json"
    main(str(output))
    print(f"Wrote {output}")
