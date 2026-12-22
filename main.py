import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path


def prefix(text: str) -> str:
    if not 1 <= len(text) <= 80 or text != text.strip() or any(
        symbol in '/\\:*?"<>|' or ord(symbol) < 32 for symbol in text
    ):
        raise argparse.ArgumentTypeError("нужен префикс от 1 до 80 символов без запрещённых знаков")
    return text


def plan(folder: Path, name: str, pattern: str, start: int, width: int) -> list[Move]:
    entries = list(folder.iterdir())
    matching = [entry for entry in entries
                if fnmatchcase(entry.name.casefold(), pattern.casefold())
                and not entry.is_symlink() and entry.is_file()]
    matching.sort(key=lambda item: (item.name.casefold(), item.name))
    moves = []
    for position, source in enumerate(matching, start):
        target = folder / f"{name}_{position:0{width}d}{source.suffix}"
        if source.name != target.name:
            moves.append(Move(source, target))

    moving = {item.source.name for item in moves}
    occupied = {item.name.casefold() for item in entries if item.name not in moving}
    for item in moves:
        key = item.target.name.casefold()
        if key in occupied:
            raise ValueError(f"имя уже занято — {item.target.name}")
        occupied.add(key)
    return moves


def move_file(source: Path, target: Path) -> None:
    if os.name == "nt":
        source.rename(target)
        return

    # A hard link reserves the name without overwriting an existing file.
    os.link(source, target, follow_symlinks=False)
    try:
        source.unlink()
    except OSError:
        target.unlink()
        raise


def apply(moves: list[Move]) -> None:
    staging = [item.source.with_name(f".rename-{uuid4().hex}.tmp") for item in moves]
    staged = 0
    finished = 0
    try:
        for item, temporary in zip(moves, staging):
            move_file(item.source, temporary)
            staged += 1
        for item, temporary in zip(moves, staging):
            move_file(temporary, item.target)
            finished += 1
    except OSError as error:
        failures = []

        def undo(source: Path, target: Path) -> None:
            try:
                move_file(source, target)
            except OSError:
                failures.append(f"{source.name} → {target.name}")

        for index in range(finished - 1, -1, -1):
            undo(moves[index].target, staging[index])
        for index in range(staged - 1, -1, -1):
            if staging[index].exists():
                undo(staging[index], moves[index].source)
        if failures:
            raise OSError("не все имена удалось восстановить — " + ", ".join(failures)) from error
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Пакетное переименование файлов.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("prefix", type=prefix)
    parser.add_argument("--pattern", default="*", help="шаблон имён, например *.jpg")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--width", type=int, default=3, help="минимальная длина номера")
    parser.add_argument("--apply", action="store_true", help="подтвердить переименование")
    args = parser.parse_args()
    if not 0 <= args.start <= 1_000_000_000 or not 1 <= args.width <= 12:
        parser.error("номер отсчёта должен быть от 0 до 1 млрд, ширина — от 1 до 12")

    try:
        moves = plan(args.folder, args.prefix, args.pattern, args.start, args.width)
        for item in moves:
            print(f"{item.source.name} → {item.target.name}")
        if args.apply:
            apply(moves)
            print(f"Переименовано файлов — {len(moves)}.")
        else:
            print(f"Предпросмотр. Предложено изменений — {len(moves)}.")
    except (ValueError, OSError) as error:
        parser.exit(1, f"Ошибка переименования — {error}.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
