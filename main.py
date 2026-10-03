

import sys
sys.path.insert(0, "src")

from report import main as run_pipeline

if __name__ == "__main__":
    run_pipeline()
    print("\nNext step: run 'python src/review.py' to review and approve sections.")