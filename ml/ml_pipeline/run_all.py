"""
Master runner — executes the full BME688 + SCD30 ML pipeline end-to-end.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    from preprocess import preprocess_pipeline
    from features import feature_engineering_pipeline
    from train_anomaly import train_pipeline
    from inference import run_batch_mode
    from config import REPO_ROOT

    preprocess_pipeline()
    feature_engineering_pipeline()
    train_pipeline()

    test_session = REPO_ROOT / "session_007.csv"
    if test_session.exists():
        run_batch_mode(str(test_session))


if __name__ == "__main__":
    main()
