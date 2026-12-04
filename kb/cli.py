import argparse


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kb", description="База знаний")
    parser.parse_args(argv)
    parser.print_help()
    return 0
