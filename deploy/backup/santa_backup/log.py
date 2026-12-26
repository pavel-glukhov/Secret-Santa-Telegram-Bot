from datetime import datetime


def log(text: str) -> None:
    print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {text}', flush=True)
