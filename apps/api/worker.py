import time


def main() -> None:
    print("worker ready: agent runs and ingestion jobs would be consumed here")
    while True:
        time.sleep(30)


if __name__ == "__main__":
    main()
